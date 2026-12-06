from __future__ import annotations

import os
import tempfile
import time
import unittest
from collections.abc import AsyncIterator, Mapping
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.processing import ProcessingContext, ProcessingResult
from app.storage.local import DiskFullError, LocalDatasetStorage, RemoteFile
from las_fixtures import build_las
from object_fixtures import DirectoryObjectStore


async def _chunks(data: bytes) -> AsyncIterator[bytes]:
    yield data


class ObjectBackedStorageTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "disk"
        self.objects = DirectoryObjectStore(Path(directory.name) / "bucket")
        self.storage = LocalDatasetStorage(
            self.root,
            max_upload_bytes=1 << 20,
            objects=self.objects,
            cache_max_bytes=10,
        )

    async def test_upload_and_record_are_restored_from_the_bucket(self) -> None:
        await self.storage.save("pc_1", ".las", _chunks(b"point-cloud"))
        self.storage.write_record("pc_1", {"filename": "survey.las"})
        fresh = LocalDatasetStorage(
            self.root.parent / "new-disk",
            max_upload_bytes=1 << 20,
            objects=self.objects,
        )

        self.assertEqual(["pc_1"], fresh.list_record_ids())
        self.assertEqual({"filename": "survey.las"}, fresh.read_record("pc_1"))
        self.assertEqual(b"point-cloud", fresh.find("pc_1").read_bytes())

        fresh.discard_upload("pc_1")
        fresh.delete_record("pc_1")
        self.assertEqual({}, self.objects.list(""))

    def test_converted_files_are_published_to_the_bucket(self) -> None:
        result = self.storage.new_staging_dir("pc_1") / "result"
        result.mkdir()
        (result / "metadata.json").write_text("{}", encoding="utf-8")
        (result / "octree.bin").write_bytes(b"0123456789")

        self.storage.publish_converted("pc_1", result)

        self.assertFalse((self.root / "converted" / "pc_1").exists())
        self.assertTrue(self.storage.has_converted("pc_1"))
        self.assertEqual(
            RemoteFile("converted/pc_1/octree.bin", 10),
            self.storage.converted_file("pc_1", "octree.bin"),
        )
        self.storage.discard_converted("pc_1")
        self.assertEqual({}, self.objects.list(""))

    async def test_cache_pruning_keeps_only_recent_or_unverified_uploads(self) -> None:
        oldest, _ = await self.storage.save(
            "pc_old", ".las", _chunks(b"a" * 8)
        )
        newest, _ = await self.storage.save(
            "pc_new", ".las", _chunks(b"b" * 8)
        )
        old_time = time.time() - 3600
        os.utime(oldest, (old_time, old_time))
        os.utime(newest, (old_time + 60, old_time + 60))

        self.assertEqual(8, self.storage.prune_cache())
        self.assertFalse(oldest.exists())
        self.assertTrue(newest.exists())
        self.assertEqual(b"a" * 8, self.storage.find("pc_old").read_bytes())

    def test_disk_reserve_is_enforced_before_upload(self) -> None:
        self.storage.min_free_bytes = 10
        with mock.patch.object(self.storage, "free_bytes", return_value=10):
            with self.assertRaises(DiskFullError):
                self.storage.ensure_free(1)


class _ResultProcessor:
    key = "test-result"
    input_schema: Mapping[str, object] = {"type": "object"}

    def execute(
        self,
        context: ProcessingContext,
        parameters: Mapping[str, object],
    ) -> ProcessingResult:
        output = context.output_directory
        output.mkdir()
        metadata = output / "metadata.json"
        metadata.write_text('{"version":"2.0"}', encoding="utf-8")
        (output / "octree.bin").write_bytes(b"0123456789")
        return ProcessingResult(output, metadata)


class ObjectBackedViewerTest(unittest.TestCase):
    def test_viewer_reads_remote_metadata_and_range_requests(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            objects = DirectoryObjectStore(root / "bucket")
            settings = Settings(
                storage_root=root / "disk",
                max_upload_bytes=1 << 20,
            )
            app = create_app(settings, _ResultProcessor(), objects=objects)

            with TestClient(app) as client:
                upload = client.post(
                    "/api/upload",
                    files={"file": ("sample.las", build_las())},
                )
                self.assertEqual(201, upload.status_code)
                point_cloud_id = upload.json()["id"]
                started = client.post(f"/api/pointcloud/{point_cloud_id}/convert")
                self.assertEqual(202, started.status_code)

                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    detail = client.get(f"/api/pointcloud/{point_cloud_id}").json()
                    if detail["status"] == "ready":
                        break
                    time.sleep(0.01)
                else:
                    self.fail("conversion did not finish")

                metadata = client.get(detail["viewerUrl"])
                octree = client.get(
                    f"/api/pointcloud/{point_cloud_id}/viewer/octree.bin",
                    headers={"Range": "bytes=2-5"},
                )

            self.assertEqual({"version": "2.0"}, metadata.json())
            self.assertEqual(206, octree.status_code)
            self.assertEqual(b"2345", octree.content)
            self.assertEqual("bytes 2-5/10", octree.headers["content-range"])
            self.assertFalse((root / "disk" / "converted" / point_cloud_id).exists())


class MigrationTest(unittest.TestCase):
    def test_migration_is_repeatable_and_keeps_unserved_files(self) -> None:
        from app.storage import migrate

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "disk"
            objects = DirectoryObjectStore(Path(temporary) / "bucket")
            files = {
                "uploads/pc_1.las": b"upload",
                "converted/pc_1/octree.bin": b"octree",
                "metadata/pc_1.json": b"{}",
                "converted/.pc_2-staging/octree.bin": b"working",
                "uploads/pc_2.las.part": b"partial",
            }
            for key, data in files.items():
                path = root / key
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            (root / "app.db").write_bytes(b"database")

            with (
                mock.patch.dict(
                    os.environ,
                    {"APP_STORAGE_ROOT": str(root), "APP_STORAGE": "s3"},
                    clear=True,
                ),
                mock.patch.object(migrate.Settings, "object_store", return_value=objects),
                mock.patch("builtins.print"),
            ):
                self.assertEqual(0, migrate.main([]))
                self.assertEqual(0, migrate.main(["--drop-served"]))

            self.assertEqual(
                {
                    "uploads/pc_1.las",
                    "converted/pc_1/octree.bin",
                    "metadata/pc_1.json",
                },
                set(objects.list("")),
            )
            self.assertEqual(3, len(objects.puts))
            self.assertFalse((root / "converted" / "pc_1").exists())
            self.assertTrue((root / "uploads" / "pc_1.las").exists())
            self.assertTrue((root / "app.db").exists())


if __name__ == "__main__":
    unittest.main()
