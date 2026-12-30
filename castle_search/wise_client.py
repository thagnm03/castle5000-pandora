"""Client for Oxford WISE's standalone HTTP API."""

import json
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel

from .planning import SIGLIP


class WiseUnavailable(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class Box(BaseModel):
    x: float
    y: float
    w: float
    h: float


class WiseHit(BaseModel):
    media_id: int
    vector_id: int
    distance: float
    bbox: Box | None = None


class WiseClient:
    def __init__(self, base_url: str, transport=None):
        url = urlsplit(base_url)
        if url.scheme not in {"http", "https"} or not url.netloc or not url.path.strip("/"):
            raise ValueError("WISE_URL must point to a standalone WISE project.")
        self.http = httpx.Client(
            base_url=base_url.rstrip("/") + "/",
            timeout=httpx.Timeout(75, connect=5),
            transport=transport,
            trust_env=False,
        )

    def close(self):
        self.http.close()

    def request(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            response = self.http.request(method, path, **kwargs)
            response.raise_for_status()
            return response
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            raise WiseUnavailable(f"WISE trả HTTP {status}.", status_code=status) from error
        except httpx.RequestError as error:
            raise WiseUnavailable("Không kết nối được với WISE.") from error

    def info(self) -> dict:
        return self.request("GET", "info").json()

    def image_models(self) -> list[str]:
        return self.info().get("search_targets", {}).get("image", [])

    def search(self, text: str, model: str, limit: int) -> list[WiseHit]:
        term = {"term_id": "castle-text", "is_negative": False, "txt": text}
        response = self.request(
            "POST", "search2",
            params={
                "search_in": "image", "feature_extractor_id": model,
                "start": 0, "end": limit, "add_prefix": str(model == SIGLIP).lower(),
            },
            files={"query_term": (None, json.dumps(term, ensure_ascii=False))},
        )
        try:
            results = response.json()["image_results"]
            return [WiseHit.model_validate(hit) for hit in results["vectors"]] if results else []
        except (KeyError, TypeError, ValueError) as error:
            raise WiseUnavailable("Dữ liệu WISE trả về không khớp định dạng kết quả ảnh.") from error
