"""Gửi đáp án Castle5000 theo mục 6–8 trong hướng dẫn DRES của lớp."""

from pathlib import Path
from typing import Literal

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

API = "https://dres.2hbread.com/api/v2/"


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    task: str = Field(min_length=1)
    mode: Literal["KIS", "QA"]
    media_id: int | None = None
    text: str | None = Field(default=None, min_length=1, max_length=500)


class Dres:
    def __init__(self, settings, transport=None):
        self.session = settings.get("DRES_SESSION", "").strip()
        self.evaluation = settings.get("DRES_EVALUATION_ID", "").strip()
        self.enabled = bool(self.session and self.evaluation)
        self.transport = transport

    def request(self, method, path, body=None):
        if not self.enabled:
            raise HTTPException(409, "Chưa cấu hình phiên thi DRES.")
        try:
            with httpx.Client(base_url=API, timeout=10, transport=self.transport, trust_env=False) as client:
                response = client.request(method, path, params={"session": self.session}, json=body)
        except httpx.RequestError:
            raise HTTPException(502, "Mất kết nối. Kiểm tra trên DRES trước khi gửi lại.") from None
        if response.status_code == 401:
            raise HTTPException(401, "Phiên DRES đã hết hạn.")
        if response.status_code == 404 and method == "GET":
            return None
        if response.status_code in (400, 404, 412):
            raise HTTPException(409, f"DRES từ chối yêu cầu (HTTP {response.status_code}).")
        if response.status_code == 202:
            return {"submission": "INDETERMINATE"}
        if response.status_code == 200:
            try:
                data = response.json()
                if isinstance(data, dict):
                    return data
            except ValueError:
                pass
        raise HTTPException(502, "Không xác định được kết quả. Hãy kiểm tra trên DRES.")

    def current_task(self):
        data = self.request("GET", f"client/evaluation/currentTask/{self.evaluation}")
        if not data:
            return None
        name = str(data.get("name") or "")
        kind = str(data.get("taskType") or "").lower()
        if "question" in kind or name.upper().startswith("QA"):
            mode = "QA"
        elif "known" in kind or name.upper().startswith("KIS"):
            mode = "KIS"
        else:
            raise HTTPException(409, "Không nhận diện được loại câu hỏi trên DRES.")
        key = data.get("taskId") or data.get("id") or name
        if not key:
            raise HTTPException(409, "DRES chưa cung cấp mã câu hỏi.")
        return {"task": str(key), "mode": mode, "name": name or str(key)}

    def submit(self, item: Submission, filename: str | None):
        current = self.current_task()
        if not current or (item.task, item.mode) != (current["task"], current["mode"]):
            raise HTTPException(409, "Câu hỏi đã thay đổi. Cập nhật đề trước khi gửi.")
        if item.mode == "KIS" and filename and item.text is None:
            answer = {
                "mediaItemName": f"day1_Kitchen_{Path(filename).stem}",
                "mediaItemCollectionName": "castle5000",
            }
        elif item.mode == "QA" and item.text and item.media_id is None:
            answer = {"text": item.text}
        else:
            raise HTTPException(422, "Câu KIS cần một ảnh, câu QA cần câu trả lời bằng chữ.")
        body = {"answerSets": [{"answers": [answer]}]}
        result = self.request("POST", f"submit/{self.evaluation}", body)
        verdict = result.get("submission")
        if verdict not in ("CORRECT", "WRONG", "INDETERMINATE", "UNDECIDABLE"):
            raise HTTPException(502, "Chưa rõ kết quả. Hãy kiểm tra trên DRES trước khi gửi lại.")
        return {"verdict": verdict}
