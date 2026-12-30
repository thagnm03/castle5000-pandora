import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from castle_search.web import create_app


class DresTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        db = Path(tmp) / "test.db"
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("CREATE TABLE media (id INTEGER, path TEXT, media_type TEXT)")
            conn.execute("INSERT INTO media VALUES (7, 'data/08_102.jpg', 'IMAGE')")
        settings = {"WISE_DB": str(db), "DRES_SESSION": "test-only", "DRES_EVALUATION_ID": "practice"}
        self.task = {"name": "KIS01", "taskType": "Known-Item Search", "taskId": "q1"}
        self.posts = []
        self.status = 200
        self.item = {"task": "q1", "mode": "KIS", "media_id": 7}
        self.headers = {"X-DRES-Confirm": "yes"}
        app = create_app(settings, dres_transport=httpx.MockTransport(self.mock_dres))
        self.client = self.enterContext(TestClient(app))

    def mock_dres(self, request):
        self.assertEqual(request.url.params["session"], "test-only")
        if request.method == "GET":
            self.assertEqual(request.url.path, "/api/v2/client/evaluation/currentTask/practice")
            return httpx.Response(200, json=self.task) if self.task else httpx.Response(404)
        self.assertEqual(request.url.path, "/api/v2/submit/practice")
        self.posts.append(json.loads(request.content))
        return httpx.Response(self.status, json={"submission": "CORRECT"})

    def send(self, item):
        return self.client.post("/api/dres/submit", json=item, headers=self.headers)

    def test_disabled_without_session(self):
        with TestClient(create_app({})) as client:
            self.assertEqual(client.get("/api/dres/status").json(), {"enabled": False})
            self.assertEqual(client.get("/api/dres/task").status_code, 409)

    def test_kis_uses_catalog_and_preserves_leading_zero(self):
        task = self.client.get("/api/dres/task").json()
        self.assertEqual(task, {"task": "q1", "name": "KIS01", "mode": "KIS"})
        self.assertEqual(self.send(self.item).json(), {"verdict": "CORRECT"})
        answer = {"mediaItemName": "day1_Kitchen_08_102", "mediaItemCollectionName": "castle5000"}
        self.assertEqual(self.posts, [{"answerSets": [{"answers": [answer]}]}])

    def test_qa_only_sends_trimmed_text(self):
        self.task = {"name": "QA02", "taskType": "Question & Answer Text"}
        self.status = 202
        response = self.send({"task": "QA02", "mode": "QA", "text": "  3 "})
        self.assertEqual(response.json()["verdict"], "INDETERMINATE")
        self.assertEqual(self.posts, [{"answerSets": [{"answers": [{"text": "3"}]}]}])

    def test_invalid_or_stale_task_never_posts(self):
        self.assertEqual(self.send(dict(self.item, media_id=1234)).status_code, 404)
        self.assertEqual(self.send(dict(self.item, text="3")).status_code, 422)
        self.assertEqual(self.send(dict(self.item, mode="QA")).status_code, 409)
        self.assertEqual(self.send(dict(self.item, task="old")).status_code, 409)
        self.task = None
        self.assertEqual(self.send(self.item).status_code, 409)
        self.assertFalse(self.posts)

    def test_requires_confirmation_and_same_origin(self):
        self.assertEqual(self.client.post("/api/dres/submit", json=self.item).status_code, 403)
        self.headers["Origin"] = "https://example.invalid"
        self.assertEqual(self.send(self.item).status_code, 403)
        self.assertFalse(self.posts)

    def test_rejection_does_not_retry_or_reveal_session(self):
        self.status = 412
        result = self.send(self.item)
        self.assertEqual(result.status_code, 409)
        self.assertNotIn("test-only", result.text)
        self.assertEqual(len(self.posts), 1)
