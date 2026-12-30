"""HTTP entry points for query planning, retrieval and image delivery."""

import os
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from .dres import Dres, Submission
from .planning import OWLV2, SIGLIP, SearchRequest, plan_query
from .retrieval import Catalog, Retriever, SearchResult
from .wise_client import WiseClient, WiseUnavailable

STATIC = Path(__file__).with_name("static")


def create_app(settings=None, transport=None, dres_transport=None) -> FastAPI:
    settings = os.environ if settings is None else settings
    base_url = settings.get("WISE_URL", "http://127.0.0.1:9670/castle5000/")
    public_url = settings.get("WISE_PUBLIC_URL", base_url)
    db = Path(settings.get("WISE_DB", "runtime/projects/castle5000/metadata/internal.db"))
    catalog_lock = Lock()
    dres = Dres(settings, transport=dres_transport)

    @asynccontextmanager
    async def lifespan(app):
        app.state.wise = WiseClient(base_url, transport=transport)
        app.state.catalog = None
        try:
            yield
        finally:
            app.state.wise.close()

    app = FastAPI(title="Castle5000 Advanced Search", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    def catalog(request: Request) -> Catalog:
        with catalog_lock:
            if request.app.state.catalog is None:
                try:
                    loaded = Catalog.load(db)
                except sqlite3.Error as error:
                    raise HTTPException(503, "Chưa đọc được danh mục ảnh của WISE.") from error
                if not loaded.frames:
                    raise HTTPException(503, "Chưa có ảnh Castle5000 trong project WISE.")
                request.app.state.catalog = loaded
            return request.app.state.catalog

    def parse(body: SearchRequest):
        try:
            return plan_query(body)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(STATIC / "index.html")

    @app.get("/wise", include_in_schema=False)
    def wise_home():
        return RedirectResponse(public_url)

    @app.get("/api/status")
    def status(request: Request):
        try:
            model_ids = request.app.state.wise.image_models()
        except WiseUnavailable as error:
            raise HTTPException(503, str(error)) from error
        return {"images": len(catalog(request).frames), "semantic": SIGLIP in model_ids,
                "spatial": OWLV2 in model_ids}

    @app.post("/api/plan")
    def preview(body: SearchRequest):
        plan = parse(body)
        return {"plan": plan, "routes": plan.routes()}

    @app.post("/api/search", response_model=SearchResult)
    def search(body: SearchRequest, request: Request):
        plan = parse(body)
        wise = request.app.state.wise
        try:
            if plan.spatial and OWLV2 not in wise.image_models():
                raise HTTPException(503, "Chỉ mục OWLv2 chưa sẵn sàng. Bạn vẫn có thể tìm theo mô tả, giờ và trước/sau.")
            return Retriever(wise, catalog(request)).search(plan, body.limit, body.max_gap)
        except WiseUnavailable as error:
            raise HTTPException(503, str(error)) from error

    @app.get("/api/dres/status")
    def dres_status():
        return {"enabled": dres.enabled}

    @app.get("/api/dres/task")
    def dres_task():
        return dres.current_task()

    @app.post("/api/dres/submit")
    def submit(body: Submission, request: Request):
        if request.headers.get("X-DRES-Confirm") != "yes":
            raise HTTPException(403, "Cần xác nhận trước khi gửi bài.")
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "Chỉ nhận bài từ giao diện đang mở.")
        filename = None
        if body.media_id is not None:
            frame = catalog(request).frames.get(body.media_id)
            if frame is None:
                raise HTTPException(404, "Ảnh không có trong danh mục Castle5000.")
            filename = frame.filename
        return dres.submit(body, filename)

    @app.get("/media/{media_id}", include_in_schema=False)
    def media(media_id: int, request: Request, thumbnail: bool = False):
        if not catalog(request).contains(media_id, None):
            raise HTTPException(404, "Không tìm thấy ảnh.")
        wise = request.app.state.wise
        try:
            if thumbnail:
                try:
                    result = wise.request("GET", "thumbnail", params={"media_id": media_id, "timestamp": 0})
                except WiseUnavailable as error:
                    if error.status_code != 404:
                        raise
                    result = wise.request("GET", f"media/{media_id}")
            else:
                result = wise.request("GET", f"media/{media_id}")
        except WiseUnavailable as error:
            raise HTTPException(502, str(error)) from error
        content_type = result.headers.get("content-type", "")
        if not content_type.startswith("image/"):
            raise HTTPException(502, "WISE không trả về ảnh.")
        return Response(result.content, media_type=content_type, headers={"Cache-Control": "public, max-age=300"})

    return app


app = create_app()
