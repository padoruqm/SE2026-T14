from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from las_fixtures import build_las

PICKED = {
    "x": 334512.125,
    "y": 6252104.875,
    "z": 41.37,
    "title": "Power pole",
    "description": "Leaning to the north",
    "attributes": {"classification": 14, "intensity": 812, "source": "pick"},
}


class AnnotationsApiTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.root = Path(temporary_directory.name).resolve()
        settings = Settings(storage_root=self.root, max_upload_bytes=1024 * 1024)
        self.client = TestClient(create_app(settings), raise_server_exceptions=False)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.dataset_id = self._upload()

    def _upload(self) -> str:
        response = self.client.post(
            "/api/upload", files={"file": ("survey.las", build_las())}
        )
        self.assertEqual(201, response.status_code)
        return response.json()["id"]

    def _url(self, dataset_id: str | None = None) -> str:
        return f"/api/pointcloud/{dataset_id or self.dataset_id}/annotations"

    def _create(self, body: dict | None = None) -> dict:
        response = self.client.post(self._url(), json=body or PICKED)
        self.assertEqual(201, response.status_code, response.text)
        return response.json()

    def _assert_error(self, response, status: int, code: str) -> dict:
        self.assertEqual(status, response.status_code, response.text)
        error = response.json()["error"]
        self.assertEqual(code, error["code"])
        self.assertTrue(error["requestId"].startswith("req_"))
        return error

    def test_a_new_dataset_has_no_annotations(self) -> None:
        response = self.client.get(self._url())

        self.assertEqual(200, response.status_code)
        self.assertEqual([], response.json())

    def test_create_returns_the_annotation_exactly_as_sent_with_an_id(self) -> None:
        created = self._create()

        self.assertTrue(created["id"].startswith("an_"))
        self.assertIn("createdAt", created)
        for key, value in PICKED.items():
            self.assertEqual(value, created[key])

    def test_annotations_survive_a_reload_in_creation_order(self) -> None:
        first = self._create()
        second = self._create({"x": 1.5, "y": 2.5, "z": 3.5, "title": "Gap"})

        # A fresh app over the same storage stands in for a server restart.
        settings = Settings(storage_root=self.root, max_upload_bytes=1024 * 1024)
        with TestClient(create_app(settings)) as restarted:
            listed = restarted.get(self._url()).json()

        self.assertEqual([first, second], listed)
        self.assertIsNone(listed[1]["description"])
        self.assertIsNone(listed[1]["attributes"])

    def test_positions_keep_full_precision(self) -> None:
        body = {"x": 500012.3456789, "y": 2000045.987654321, "z": -12.25, "title": "P"}

        created = self._create(body)

        self.assertEqual(500012.3456789, created["x"])
        self.assertEqual(2000045.987654321, created["y"])

    def test_storage_is_a_json_file_next_to_the_dataset_record(self) -> None:
        created = self._create()

        stored = self.root / "metadata" / f"{self.dataset_id}.annotations.json"
        self.assertEqual([created], json.loads(stored.read_text(encoding="utf-8")))

    def test_the_annotation_file_is_not_listed_as_a_point_cloud(self) -> None:
        self._create()

        listed = self.client.get("/api/pointcloud").json()

        self.assertEqual([self.dataset_id], [item["id"] for item in listed])

    def test_delete_removes_only_that_annotation(self) -> None:
        first = self._create()
        second = self._create()

        response = self.client.delete(f"{self._url()}/{first['id']}")

        self.assertEqual(204, response.status_code)
        self.assertEqual([second], self.client.get(self._url()).json())

    def test_deleting_an_unknown_annotation_is_not_found(self) -> None:
        self._create()

        response = self.client.delete(f"{self._url()}/an_missing")

        self._assert_error(response, 404, "NOT_FOUND")
        self.assertEqual(1, len(self.client.get(self._url()).json()))

    def test_unknown_dataset_is_not_found_for_every_method(self) -> None:
        url = self._url("pc_missing")

        self._assert_error(self.client.get(url), 404, "NOT_FOUND")
        self._assert_error(self.client.post(url, json=PICKED), 404, "NOT_FOUND")
        self._assert_error(self.client.delete(f"{url}/an_x"), 404, "NOT_FOUND")
        self.assertFalse((self.root / "metadata" / "pc_missing.annotations.json").exists())

    def test_invalid_bodies_are_rejected(self) -> None:
        invalid = [
            {k: v for k, v in PICKED.items() if k != "x"},
            {**PICKED, "x": "east"},
            {**PICKED, "title": ""},
            {**PICKED, "title": "t" * 201},
            {**PICKED, "description": "d" * 2001},
            {**PICKED, "attributes": {"nested": {"a": 1}}},
            {**PICKED, "attributes": [1, 2]},
            {**PICKED, "attributes": {f"k{i}": i for i in range(33)}},
            {**PICKED, "colour": "red"},
        ]
        for body in invalid:
            with self.subTest(body=body):
                response = self.client.post(self._url(), json=body)
                self._assert_error(response, 422, "VALIDATION_ERROR")

        self.assertEqual([], self.client.get(self._url()).json())

    def test_non_finite_coordinates_are_rejected(self) -> None:
        for raw in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(raw=raw):
                body = f'{{"x": {raw}, "y": 0, "z": 0, "title": "bad"}}'
                response = self.client.post(
                    self._url(),
                    content=body,
                    headers={"Content-Type": "application/json"},
                )
                self.assertEqual(422, response.status_code)

    def test_deleting_the_dataset_removes_its_annotations(self) -> None:
        self._create()
        stored = self.root / "metadata" / f"{self.dataset_id}.annotations.json"
        self.assertTrue(stored.exists())

        response = self.client.delete(f"/api/pointcloud/{self.dataset_id}")

        self.assertEqual(204, response.status_code)
        self.assertFalse(stored.exists())
        self._assert_error(self.client.get(self._url()), 404, "NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
