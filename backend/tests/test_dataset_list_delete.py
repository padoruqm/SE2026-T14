from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.jobs.store import JobState
from app.main import create_app
from app.services.las_metadata import LasBounds, LasMetadata
from las_fixtures import build_las

CROPPED = LasMetadata(
    point_count=10,
    bounds=LasBounds(1.0, 2.0, 3.0, 4.0, 5.0, 6.0),
    crs=None,
)


class DatasetListDeleteTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.root = Path(temporary_directory.name).resolve()
        settings = Settings(storage_root=self.root, max_upload_bytes=1024 * 1024)
        self.client = TestClient(create_app(settings), raise_server_exceptions=False)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.storage = self.client.app.state.storage
        self.job_store = self.client.app.state.job_store

    def _upload(self, filename: str = "survey.las") -> str:
        response = self.client.post(
            "/api/upload", files={"file": (filename, build_las())}
        )
        self.assertEqual(201, response.status_code)
        return response.json()["id"]

    def _publish(self, dataset_id: str) -> None:
        staging = self.storage.new_staging_dir(dataset_id)
        (staging / "metadata.json").write_text('{"version": "2.0"}', encoding="utf-8")
        self.storage.publish_converted(dataset_id, staging)

    def _result(self, source_id: str) -> str:
        staging = self.storage.new_staging_dir("crop")
        (staging / "metadata.json").write_text('{"version": "2.0"}', encoding="utf-8")
        service = self.client.app.state.crops._datasets
        return service.create_result(source_id, "crop.las", CROPPED, staging).id

    def _assert_error(self, response, status: int, code: str) -> None:
        self.assertEqual(status, response.status_code)
        error = response.json()["error"]
        self.assertEqual(code, error["code"])
        self.assertTrue(error["requestId"].startswith("req_"))

    def test_an_empty_store_lists_nothing(self) -> None:
        response = self.client.get("/api/pointcloud")

        self.assertEqual(200, response.status_code)
        self.assertEqual([], response.json())

    def test_lists_every_point_cloud_newest_first_in_the_detail_shape(self) -> None:
        first = self._upload("first.las")
        second = self._upload("second.las")
        self._publish(second)
        result = self._result(second)

        response = self.client.get("/api/pointcloud")

        self.assertEqual(200, response.status_code)
        listed = response.json()
        self.assertEqual([result, second, first], [item["id"] for item in listed])
        for item in listed:
            self.assertEqual(
                item, self.client.get(f"/api/pointcloud/{item['id']}").json()
            )
        self.assertEqual("first.las", listed[2]["filename"])
        self.assertEqual("uploaded", listed[2]["status"])
        self.assertEqual(second, listed[0]["sourceId"])
        self.assertEqual("ready", listed[1]["status"])

    def test_records_without_a_creation_time_sort_last_and_still_load(self) -> None:
        old = self._upload("old.las")
        record_path = self.root / "metadata" / f"{old}.json"
        record = json.loads(record_path.read_text(encoding="utf-8"))
        del record["created_at"]
        record_path.write_text(json.dumps(record), encoding="utf-8")
        new = self._upload("new.las")

        listed = self.client.get("/api/pointcloud").json()

        self.assertEqual([new, old], [item["id"] for item in listed])
        self.assertEqual(200, self.client.get(f"/api/pointcloud/{old}").status_code)

    def test_a_damaged_record_does_not_hide_the_others(self) -> None:
        good = self._upload()
        (self.root / "metadata" / "pc_damaged.json").write_text(
            "{not json", encoding="utf-8"
        )

        listed = self.client.get("/api/pointcloud").json()

        self.assertEqual([good], [item["id"] for item in listed])

    def test_a_point_cloud_whose_data_is_gone_is_not_listed(self) -> None:
        kept = self._upload()
        lost = self._upload()
        self.storage.discard_upload(lost)

        listed = self.client.get("/api/pointcloud").json()

        self.assertEqual([kept], [item["id"] for item in listed])

    def test_delete_removes_the_upload_the_converted_files_and_the_record(self) -> None:
        dataset_id = self._upload()
        self._publish(dataset_id)

        response = self.client.delete(f"/api/pointcloud/{dataset_id}")

        self.assertEqual(204, response.status_code)
        self.assertEqual(b"", response.content)
        self.assertIsNone(self.storage.find(dataset_id))
        self.assertFalse(self.storage.has_converted(dataset_id))
        self.assertIsNone(self.storage.read_record(dataset_id))
        self.assertEqual([], sorted(self.root.rglob(f"*{dataset_id}*")))
        self._assert_error(
            self.client.get(f"/api/pointcloud/{dataset_id}"), 404, "NOT_FOUND"
        )
        self.assertEqual([], self.client.get("/api/pointcloud").json())

    def test_delete_leaves_other_point_clouds_alone(self) -> None:
        deleted = self._upload()
        kept = self._upload()
        self._publish(kept)

        self.assertEqual(204, self.client.delete(f"/api/pointcloud/{deleted}").status_code)

        self.assertEqual(200, self.client.get(f"/api/pointcloud/{kept}").status_code)
        self.assertEqual("ready", self.client.get(f"/api/pointcloud/{kept}").json()["status"])

    def test_deleting_twice_reports_not_found(self) -> None:
        dataset_id = self._upload()
        self.client.delete(f"/api/pointcloud/{dataset_id}")

        self._assert_error(
            self.client.delete(f"/api/pointcloud/{dataset_id}"), 404, "NOT_FOUND"
        )

    def test_deleting_an_unknown_id_reports_not_found(self) -> None:
        self._assert_error(
            self.client.delete("/api/pointcloud/pc_unknown"), 404, "NOT_FOUND"
        )

    def test_delete_is_refused_while_a_job_is_queued_or_running(self) -> None:
        for job_type in ("convert", "crop"):
            with self.subTest(job_type=job_type):
                dataset_id = self._upload()
                job = self.job_store.create(job_type, dataset_id)

                self._assert_error(
                    self.client.delete(f"/api/pointcloud/{dataset_id}"), 409, "CONFLICT"
                )
                self.assertIsNotNone(self.storage.find(dataset_id))
                self.assertIsNotNone(self.storage.read_record(dataset_id))

                job.transition_to(JobState.RUNNING)
                self._assert_error(
                    self.client.delete(f"/api/pointcloud/{dataset_id}"), 409, "CONFLICT"
                )

    def test_delete_works_once_the_job_has_finished(self) -> None:
        dataset_id = self._upload()
        job = self.job_store.create("convert", dataset_id)
        job.transition_to(JobState.RUNNING)
        job.transition_to(JobState.SUCCEEDED, progress=100, result_id=dataset_id)

        self.assertEqual(204, self.client.delete(f"/api/pointcloud/{dataset_id}").status_code)

    def test_a_job_on_another_point_cloud_does_not_block_delete(self) -> None:
        busy = self._upload()
        idle = self._upload()
        self.job_store.create("convert", busy)

        self.assertEqual(204, self.client.delete(f"/api/pointcloud/{idle}").status_code)

    def test_deleting_a_source_keeps_its_results(self) -> None:
        source_id = self._upload()
        self._publish(source_id)
        result_id = self._result(source_id)

        self.assertEqual(204, self.client.delete(f"/api/pointcloud/{source_id}").status_code)

        response = self.client.get(f"/api/pointcloud/{result_id}")
        self.assertEqual(200, response.status_code)
        self.assertEqual(source_id, response.json()["sourceId"])
        self.assertEqual("ready", response.json()["status"])
        self.assertEqual(
            [result_id], [item["id"] for item in self.client.get("/api/pointcloud").json()]
        )
        self._assert_error(
            self.client.get(f"/api/pointcloud/{source_id}"), 404, "NOT_FOUND"
        )

    def test_delete_with_an_unsafe_id_touches_nothing_outside_the_store(self) -> None:
        dataset_id = self._upload()
        secret = self.root / "secret.json"
        secret.write_text("{}", encoding="utf-8")
        outside_upload = self.root / "secret.las"
        outside_upload.write_bytes(b"LASF")

        for unsafe in ("..%2Fsecret", "..%2F..%2Fsecret", "..", "%2e%2e", "bad.id", "pc_1%00"):
            with self.subTest(id=unsafe):
                response = self.client.delete(f"/api/pointcloud/{unsafe}")
                self.assertEqual(404, response.status_code)

        self.assertTrue(secret.is_file())
        self.assertTrue(outside_upload.is_file())
        self.assertIsNotNone(self.storage.find(dataset_id))
        self.assertIsNotNone(self.storage.read_record(dataset_id))


if __name__ == "__main__":
    unittest.main()
