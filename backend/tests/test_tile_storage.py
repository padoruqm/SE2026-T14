from __future__ import annotations

import tempfile
import unittest
from collections.abc import AsyncIterator
from pathlib import Path

from object_fixtures import DirectoryObjectStore

from app.storage.local import InvalidStorageKeyError, LocalDatasetStorage, UploadTooLargeError


async def _chunks(*values: bytes) -> AsyncIterator[bytes]:
    for value in values:
        yield value


class TileStorageTest(unittest.IsolatedAsyncioTestCase):
    async def test_saves_and_resolves_tile_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            storage = LocalDatasetStorage(root, max_upload_bytes=8)

            path, size = await storage.save_tile("prj_1", "tile_1", ".LAS", _chunks(b"LA", b"SF"))

            self.assertEqual(root / "projects" / "prj_1" / "tiles" / "tile_1.las", path)
            self.assertEqual((4, b"LASF"), (size, path.read_bytes()))
            self.assertEqual(path, storage.tile_path("prj_1", "tile_1"))
            storage.discard_tile("prj_1", "tile_1")
            self.assertIsNone(storage.tile_path("prj_1", "tile_1"))

    async def test_rejects_unsafe_ids_and_cleans_oversized_uploads(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            storage = LocalDatasetStorage(root, max_upload_bytes=3)

            with self.assertRaises(InvalidStorageKeyError):
                await storage.save_tile("../project", "tile_1", ".las", _chunks(b"LASF"))
            with self.assertRaises(UploadTooLargeError):
                await storage.save_tile("prj_1", "tile_1", ".las", _chunks(b"LASF"))

            self.assertEqual([], list(root.rglob("*.part")))
            self.assertEqual([], list(root.rglob("tile_1.las")))

    async def test_restores_tiles_from_object_storage_and_deletes_project_data(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            objects = DirectoryObjectStore(root / "bucket")
            storage = LocalDatasetStorage(root / "disk", max_upload_bytes=8, objects=objects)
            await storage.save_tile("prj_1", "tile_1", ".las", _chunks(b"LASF"))
            restored = LocalDatasetStorage(root / "fresh", max_upload_bytes=8, objects=objects)

            path = restored.tile_path("prj_1", "tile_1")

            self.assertIsNotNone(path)
            self.assertEqual(b"LASF", path.read_bytes())
            restored.discard_project("prj_1")
            self.assertEqual({}, objects.list("projects/"))


if __name__ == "__main__":
    unittest.main()
