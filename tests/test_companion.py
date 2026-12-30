import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from email.parser import BytesParser
from email.policy import default
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from castle_search.planning import OWLV2, SIGLIP
from castle_search.web import create_app


def hit(media_id, vector_id, score, x=None):
    bbox = None if x is None else {"x": x, "y": 0.25, "w": 0.15, "h": 0.33}
    return {"media_id": str(media_id), "vector_id": str(vector_id), "distance": score, "bbox": bbox}


class CastleCompanionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.db = Path(temporary.name) / "internal.db"
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("CREATE TABLE media (id INTEGER, path TEXT, media_type TEXT)")
            conn.executemany("INSERT INTO media VALUES (?, ?, 'IMAGE')", [
                (1, "14_100.jpg"), (2, "14_90.jpg"), (3, "09_95.jpg"),
                (4, "14_101.jpg"), (5, "14_130.jpg"), (6, "14_131.jpg"),
            ])
        self.calls = []
        self.fail = False
        self.missing_thumbnail = False
        self.image_models = [SIGLIP, OWLV2]
        self.reference = {
            (SIGLIP, "someone opens a refrigerator"): [hit(3, 31, .97), hit(2, 21, .9)],
            (SIGLIP, "person in a kitchen"): [hit(3, 31, .97), hit(1, 15, .92), hit(4, 41, .8)],
            (OWLV2, "teapot"): [hit(4, 42, .99, .65), hit(1, 11, .80, .1), hit(5, 51, .80, .2)],
            (OWLV2, "person"): [hit(4, 43, .95, .1), hit(1, 12, .80, .6), hit(6, 61, .80, .6)],
        }
        app = create_app({"WISE_URL": "http://wise/castle5000/", "WISE_DB": str(self.db)},
                         transport=httpx.MockTransport(self.upstream))
        self.client = self.enterContext(TestClient(app))

    def upstream(self, request):
        if self.fail:
            return httpx.Response(503)
        if request.url.path.endswith("/info"):
            return httpx.Response(200, json={"search_targets": {"image": self.image_models}})
        if self.missing_thumbnail and request.url.path.endswith("/thumbnail"):
            return httpx.Response(404)
        if request.url.path.endswith(("/thumbnail", "/media/1")):
            return httpx.Response(200, headers={"content-type": "image/jpeg"}, content=b"jpeg fixture")
        self.assertEqual((request.method, request.url.path), ("POST", "/castle5000/search2"))
        self.assertEqual(request.url.params["search_in"], "image")
        model = request.url.params["feature_extractor_id"]
        self.assertEqual(request.url.params["add_prefix"], "true" if model == SIGLIP else "false")
        envelope = b"Content-Type: " + request.headers["content-type"].encode() + b"\r\n\r\n" + request.read()
        [part] = BytesParser(policy=default).parsebytes(envelope).iter_parts()
        self.assertEqual(part.get_param("name", header="content-disposition"), "query_term")
        payload = json.loads(part.get_payload(decode=True))
        self.assertFalse(payload["is_negative"])
        text = payload["txt"]
        self.calls.append((model, text))
        count = int(request.url.params["end"])
        return httpx.Response(200, json={"image_results": {"vectors": self.reference[(model, text)][:count]}})

    def test_vietnamese_preview_and_spatial_search_use_two_object_calls(self):
        body = {"text": "Tìm ảnh ấm trà nằm bên trái người lúc 14h"}
        preview = self.client.post("/api/plan", json=body)
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertEqual(preview.json()["routes"], ["hour", "spatial"])
        self.assertEqual(preview.json()["plan"]["spatial"], {"subject": "teapot", "relation": "left_of", "object": "person"})
        self.assertEqual(self.calls, [])
        response = self.client.post("/api/search", json=body)
        self.assertEqual(response.status_code, 200, response.text)
        [result] = response.json()["results"]
        self.assertEqual(result["image"]["media_id"], 1)
        self.assertEqual(result["spatial_evidence"]["subject"]["vector_id"], 11)
        self.assertEqual(result["spatial_evidence"]["object"]["vector_id"], 12)
        self.assertEqual(self.calls, [(OWLV2, "teapot"), (OWLV2, "person")])

    def test_combined_query_returns_boxes_and_correct_hour_clue(self):
        response = self.client.post("/api/search", json={
            "text": "teapot left of person after someone opens a refrigerator at 14h", "max_gap": 10,
        })
        self.assertEqual(response.status_code, 200, response.text)
        [result] = response.json()["results"]
        self.assertEqual(result["temporal_evidence"]["filename"], "14_90.jpg")
        self.assertIsNotNone(result["spatial_evidence"])
        self.assertEqual(self.calls[-1], (SIGLIP, "someone opens a refrigerator"))

    def test_spatial_search_reports_the_missing_index_before_searching(self):
        self.image_models = [SIGLIP]
        response = self.client.post("/api/search", json={"text": "teapot left of person"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("Chỉ mục OWLv2", response.json()["detail"])
        self.assertEqual(self.calls, [])

    def test_plain_query_keeps_wise_order_and_hour_only_calls_no_model(self):
        response = self.client.post("/api/search", json={"text": "person in a kitchen", "limit": 2})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([r["image"]["media_id"] for r in response.json()["results"]], [3, 1])
        self.calls.clear()
        response = self.client.post("/api/search", json={"hour": 14, "limit": 2})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([r["image"]["media_id"] for r in response.json()["results"]], [2, 1])
        self.assertEqual(self.calls, [])

    def test_hour_filter_can_reach_images_below_the_global_candidate_window(self):
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.executemany("INSERT INTO media VALUES (?, ?, 'IMAGE')", [
                (i, f"09_{i}.jpg") for i in range(10, 610)
            ])
        self.reference[(SIGLIP, "person in a kitchen")] = [
            hit(i, i, .9) for i in range(10, 610)
        ] + [hit(1, 1, .8)]
        response = self.client.post("/api/search", json={"text": "person in a kitchen", "hour": 14})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([r["image"]["media_id"] for r in response.json()["results"]], [1])

    def test_conflicts_and_unknown_object_labels_are_editable_errors(self):
        for query in ({"text": "person lúc 14h", "hour": 15}, {"text": "kệ gia vị bên trái người"}):
            self.assertEqual(self.client.post("/api/plan", json=query).status_code, 422)
        response = self.client.post("/api/plan", json={"text": "person lúc 14h", "parse_text": False})
        self.assertEqual(response.json()["plan"]["target"], "person lúc 14h")

    def test_status_media_and_upstream_failure(self):
        before = self.db.read_bytes()
        self.assertEqual(self.client.get("/api/status").json(), {"images": 6, "semantic": True, "spatial": True})
        self.assertEqual(self.client.get("/media/1?thumbnail=true").content, b"jpeg fixture")
        self.assertEqual(self.client.get("/media/1000").status_code, 404)
        self.assertEqual(self.db.read_bytes(), before)
        self.fail = True
        self.assertEqual(self.client.post("/api/search", json={"text": "person"}).status_code, 503)

    def test_missing_wise_thumbnail_uses_the_original_photo(self):
        self.missing_thumbnail = True
        response = self.client.get("/media/1?thumbnail=true")
        self.assertEqual((response.status_code, response.content), (200, b"jpeg fixture"))
