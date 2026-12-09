from __future__ import annotations

import asyncio
import json
import logging
import os
import posixpath
import re
import shutil
import tempfile
import time
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.errors import ConflictError
from app.storage.objects import ObjectStore

logger = logging.getLogger(__name__)

_DATASET_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_SUFFIX = re.compile(r"\.[A-Za-z0-9]{1,8}")
_RESERVED_SUFFIXES = frozenset({".part"})
_PRUNE_GRACE_SECONDS = 1800


class UploadTooLargeError(ValueError):
    pass


class InvalidStorageKeyError(ValueError):
    pass


class DiskFullError(ConflictError):
    def __init__(self, free: int, reserve: int) -> None:
        super().__init__(
            f"The server disk is nearly full ({free / 1024**3:.1f} GB free, "
            f"{reserve / 1024**3:.0f} GB are kept free)."
        )


@dataclass(frozen=True, slots=True)
class RemoteFile:
    """A file served from object storage rather than the local disk."""

    key: str
    size: int


StoredFile = Path | RemoteFile


class LocalDatasetStorage:
    def __init__(
        self,
        root: Path,
        max_upload_bytes: int,
        objects: ObjectStore | None = None,
        cache_max_bytes: int | None = None,
    ) -> None:
        self._root = root
        self._upload_root = root / "uploads"
        self._converted_root = root / "converted"
        self._record_root = root / "metadata"
        self._max_upload_bytes = max_upload_bytes
        self._objects = objects
        self._cache_max_bytes = cache_max_bytes
        self.min_free_bytes = 0

    @property
    def objects(self) -> ObjectStore | None:
        return self._objects

    def free_bytes(self) -> int:
        self._root.mkdir(parents=True, exist_ok=True)
        return shutil.disk_usage(self._root).free

    def ensure_free(self, needed: int = 0) -> None:
        free = self.free_bytes()
        if free - needed < self.min_free_bytes:
            raise DiskFullError(free, self.min_free_bytes)

    def _key(self, path: Path) -> str:
        return path.relative_to(self._root).as_posix()

    def _push(self, path: Path) -> None:
        if self._objects is not None:
            self._objects.put_file(self._key(path), path)

    def _pull(self, path: Path) -> bool:
        if self._objects is None:
            return False
        return self._objects.get_file(self._key(path), path)

    def _forget(self, *paths: Path) -> None:
        if self._objects is not None:
            self._objects.delete([self._key(path) for path in paths])

    def _forget_prefix(self, prefix: str) -> None:
        if self._objects is not None:
            self._objects.delete(list(self._objects.list(prefix)))

    @staticmethod
    def _touch(path: Path) -> Path:
        try:
            os.utime(path)
        except OSError:
            logger.warning("Could not update the cache access time for %s", path)
        return path

    async def save(
        self,
        dataset_id: str,
        suffix: str,
        chunks: AsyncIterator[bytes],
    ) -> tuple[Path, int]:
        if not _DATASET_ID.fullmatch(dataset_id):
            raise InvalidStorageKeyError("Invalid dataset id")
        if not _SUFFIX.fullmatch(suffix) or suffix.lower() in _RESERVED_SUFFIXES:
            raise InvalidStorageKeyError("Invalid file suffix")

        self._upload_root.mkdir(parents=True, exist_ok=True)
        destination = self._upload_root / f"{dataset_id}{suffix}"
        self.ensure_free()
        partial = destination.with_suffix(f"{suffix}.part")
        if destination.is_symlink() or partial.is_symlink():
            raise InvalidStorageKeyError("Refusing to write through a symbolic link")
        size = 0

        try:
            with partial.open("wb") as output:
                async for chunk in chunks:
                    size += len(chunk)
                    if size > self._max_upload_bytes:
                        raise UploadTooLargeError
                    output.write(chunk)
            partial.replace(destination)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise

        if self._objects is not None:
            await asyncio.to_thread(self._push, destination)
            await asyncio.to_thread(self.prune_cache)
        return destination, size

    async def save_tile(
        self,
        project_id: str,
        tile_id: str,
        suffix: str,
        chunks: AsyncIterator[bytes],
    ) -> tuple[Path, int]:
        if not _DATASET_ID.fullmatch(project_id) or not _DATASET_ID.fullmatch(tile_id):
            raise InvalidStorageKeyError("Invalid project or tile id")
        if suffix.lower() not in {".las", ".laz"}:
            raise InvalidStorageKeyError("Invalid tile file suffix")

        projects_root = self._root / "projects"
        if projects_root.is_symlink():
            raise InvalidStorageKeyError("Refusing to write through a symbolic link")
        project_directory = self._root / "projects" / project_id
        if project_directory.is_symlink():
            raise InvalidStorageKeyError("Refusing to write through a symbolic link")
        directory = project_directory / "tiles"
        directory.mkdir(parents=True, exist_ok=True)
        if directory.is_symlink():
            raise InvalidStorageKeyError("Refusing to write through a symbolic link")
        destination = directory / f"{tile_id}{suffix.lower()}"
        partial = directory / f"{tile_id}{suffix.lower()}.part"
        if destination.exists() or destination.is_symlink() or partial.is_symlink():
            raise InvalidStorageKeyError("A tile already exists at this storage key")
        self.ensure_free()
        size = 0
        try:
            with partial.open("xb") as output:
                async for chunk in chunks:
                    size += len(chunk)
                    if size > self._max_upload_bytes:
                        raise UploadTooLargeError
                    output.write(chunk)
            partial.replace(destination)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise

        if self._objects is not None:
            try:
                await asyncio.to_thread(self._push, destination)
                await asyncio.to_thread(self.prune_cache)
            except BaseException:
                destination.unlink(missing_ok=True)
                raise
        return destination, size

    def tile_path(self, project_id: str, tile_id: str) -> Path | None:
        if not _DATASET_ID.fullmatch(project_id) or not _DATASET_ID.fullmatch(tile_id):
            return None
        directory = self._root / "projects" / project_id / "tiles"
        if (self._root / "projects").is_symlink() or (
            self._root / "projects" / project_id
        ).is_symlink():
            return None
        if directory.is_symlink():
            return None
        if directory.is_dir():
            for path in sorted(directory.glob(f"{tile_id}.*")):
                if (
                    path.suffix.lower() in {".las", ".laz"}
                    and path.is_file()
                    and not path.is_symlink()
                ):
                    return self._touch(path)
        if self._objects is None:
            return None
        prefix = f"projects/{project_id}/tiles/{tile_id}."
        for key in sorted(self._objects.list(prefix)):
            suffix = posixpath.splitext(key)[1].lower()
            if suffix not in {".las", ".laz"}:
                continue
            path = self._root / key
            if path.is_symlink():
                return None
            if self._pull(path):
                self.prune_cache()
                return self._touch(path)
        return None

    def discard_tile(self, project_id: str, tile_id: str) -> None:
        if not _DATASET_ID.fullmatch(project_id) or not _DATASET_ID.fullmatch(tile_id):
            return
        directory = self._root / "projects" / project_id / "tiles"
        if (self._root / "projects").is_symlink() or (
            self._root / "projects" / project_id
        ).is_symlink():
            return
        if directory.is_dir() and not directory.is_symlink():
            for path in directory.glob(f"{tile_id}.*"):
                if path.is_file() or path.is_symlink():
                    path.unlink(missing_ok=True)
        self._forget_prefix(f"projects/{project_id}/tiles/{tile_id}.")

    def discard_project(self, project_id: str) -> None:
        if not _DATASET_ID.fullmatch(project_id):
            return
        directory = self._root / "projects" / project_id
        if directory.is_symlink():
            directory.unlink(missing_ok=True)
        else:
            shutil.rmtree(directory, ignore_errors=True)
        self._forget_prefix(f"projects/{project_id}/")

    def _local_upload(self, dataset_id: str) -> Path | None:
        if not _DATASET_ID.fullmatch(dataset_id) or not self._upload_root.is_dir():
            return None
        for candidate in sorted(self._upload_root.glob(f"{dataset_id}.*")):
            if (
                candidate.suffix.lower() not in _RESERVED_SUFFIXES
                and candidate.is_file()
                and not candidate.is_symlink()
            ):
                return candidate
        return None

    def _remote_uploads(self, dataset_id: str) -> list[str]:
        if self._objects is None or not _DATASET_ID.fullmatch(dataset_id):
            return []
        return sorted(
            key
            for key in self._objects.list(f"uploads/{dataset_id}.")
            if _SUFFIX.fullmatch(posixpath.splitext(key)[1])
            and posixpath.splitext(key)[1].lower() not in _RESERVED_SUFFIXES
        )

    def find(self, dataset_id: str) -> Path | None:
        """Return the stored upload for `dataset_id`, or None if there is none."""
        local = self._local_upload(dataset_id)
        if local is not None:
            return self._touch(local)
        for key in self._remote_uploads(dataset_id):
            path = self._root / key
            if self._pull(path):
                return self._touch(path)
        return None

    def has_upload(self, dataset_id: str) -> bool:
        return self._local_upload(dataset_id) is not None or bool(self._remote_uploads(dataset_id))

    def discard_upload(self, dataset_id: str) -> None:
        """Delete the stored upload for `dataset_id`; unknown ids are ignored."""
        upload = self._local_upload(dataset_id)
        if upload is not None:
            upload.unlink(missing_ok=True)
        if self._objects is not None:
            self._objects.delete(self._remote_uploads(dataset_id))

    def store_file(self, dataset_id: str, source: Path) -> Path:
        """Move a finished point cloud file into the uploads under `dataset_id`.

        Used for files the server made itself, such as a crop result, so they can be
        found, downloaded and processed like an upload. The extension is kept; an
        existing file is never replaced.
        """
        suffix = source.suffix.lower()
        if not _DATASET_ID.fullmatch(dataset_id):
            raise InvalidStorageKeyError("Invalid dataset id")
        if not _SUFFIX.fullmatch(suffix) or suffix in _RESERVED_SUFFIXES:
            raise InvalidStorageKeyError("Invalid file suffix")
        if source.is_symlink() or not source.is_file():
            raise InvalidStorageKeyError("The file to store does not exist")

        self._upload_root.mkdir(parents=True, exist_ok=True)
        destination = self._upload_root / f"{dataset_id}{suffix}"
        if destination.exists() or destination.is_symlink():
            raise InvalidStorageKeyError("A file is already stored for this dataset")
        try:
            source.rename(destination)
        except OSError:
            # Different filesystem: copy to a partial file, then swap it in.
            partial = destination.with_suffix(f"{suffix}.part")
            try:
                shutil.copyfile(source, partial)
                partial.replace(destination)
            except BaseException:
                partial.unlink(missing_ok=True)
                raise
            source.unlink()
        if self._objects is not None:
            self._push(destination)
            self.prune_cache()
        return destination

    def write_record(self, dataset_id: str, record: Mapping[str, Any]) -> None:
        """Store small JSON metadata for a dataset, replacing any earlier record.

        Records live in their own directory, not next to the uploads, because
        `find` matches every `<id>.*` file in the upload directory.
        """
        if not _DATASET_ID.fullmatch(dataset_id):
            raise InvalidStorageKeyError("Invalid dataset id")

        self._record_root.mkdir(parents=True, exist_ok=True)
        destination = self._record_root / f"{dataset_id}.json"
        partial = self._record_root / f"{dataset_id}.json.part"
        if destination.is_symlink() or partial.is_symlink():
            raise InvalidStorageKeyError("Refusing to write through a symbolic link")

        try:
            partial.write_text(json.dumps(record), encoding="utf-8")
            partial.replace(destination)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise

        self._push(destination)

    def read_record(self, dataset_id: str) -> dict[str, Any] | None:
        """Return the record for `dataset_id`, or None if there is none.

        A record that exists but cannot be parsed raises ValueError: that is a
        damaged store, not a missing dataset.
        """
        if not _DATASET_ID.fullmatch(dataset_id):
            return None
        path = self._record_root / f"{dataset_id}.json"
        if path.is_symlink() or (not path.is_file() and not self._pull(path)):
            return None
        record = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(record, dict):
            raise ValueError("Dataset record is not a JSON object")
        return record

    def list_record_ids(self) -> list[str]:
        """Return the id of every stored record, in no particular order."""
        ids: set[str] = set()
        if self._record_root.is_dir():
            ids.update(
                path.stem
                for path in self._record_root.glob("*.json")
                if _DATASET_ID.fullmatch(path.stem) and path.is_file() and not path.is_symlink()
            )
        if self._objects is not None:
            ids.update(
                stem
                for key in self._objects.list("metadata/")
                for stem, extension in [posixpath.splitext(posixpath.basename(key))]
                if extension == ".json" and _DATASET_ID.fullmatch(stem)
            )
        return list(ids)

    def delete_record(self, dataset_id: str) -> None:
        """Delete the record for `dataset_id`; unknown ids are ignored."""
        if not _DATASET_ID.fullmatch(dataset_id):
            return
        path = self._record_root / f"{dataset_id}.json"
        # unlink removes a symlink itself, never what it points to.
        path.unlink(missing_ok=True)
        self._forget(path)

    def converted_file(self, dataset_id: str, relative_path: str) -> StoredFile | None:
        """Return a regular file inside the converted result, or None.

        Anything that could leave the result directory, a path with a null byte,
        or a symbolic link anywhere on the way counts as not found.
        """
        if not _DATASET_ID.fullmatch(dataset_id) or "\0" in relative_path:
            return None
        result = self._converted_root / dataset_id
        if result.is_symlink():
            return None
        if not result.is_dir():
            return self._remote_converted_file(dataset_id, relative_path)

        # Resolve the result once, so a symlink *above* it (a symlinked storage root,
        # or /var -> /private/var on macOS) is fine; only links below it are refused.
        base = result.resolve()
        target = Path(os.path.normpath(base / relative_path))
        if not target.is_relative_to(base) or Path(os.path.realpath(target)) != target:
            return None
        return (
            target if target.is_file() else self._remote_converted_file(dataset_id, relative_path)
        )

    def _remote_converted_file(self, dataset_id: str, relative_path: str) -> RemoteFile | None:
        if self._objects is None:
            return None
        relative = posixpath.normpath(relative_path.replace("\\", "/"))
        if relative.startswith(("../", "/")) or relative in {".", ".."}:
            return None
        key = f"converted/{dataset_id}/{relative}"
        size = self._objects.size(key)
        return RemoteFile(key, size) if size is not None else None

    def has_converted(self, dataset_id: str) -> bool:
        if (self._converted_root / dataset_id).is_dir():
            return True
        return (
            self._objects is not None
            and _DATASET_ID.fullmatch(dataset_id) is not None
            and bool(self._objects.list(f"converted/{dataset_id}/"))
        )

    def discard_converted(self, dataset_id: str) -> None:
        """Delete the converted result for `dataset_id`; unknown ids are ignored."""
        if _DATASET_ID.fullmatch(dataset_id):
            destination = self._converted_root / dataset_id
            if not destination.is_symlink():
                shutil.rmtree(destination, ignore_errors=True)
            self._forget_prefix(f"converted/{dataset_id}/")

    def new_staging_dir(self, dataset_id: str) -> Path:
        """Create an empty directory next to the results for a conversion to work in."""
        self._converted_root.mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix=f".{dataset_id}-", dir=self._converted_root))

    def publish_converted(self, dataset_id: str, result: Path) -> None:
        """Make `result` the converted output for `dataset_id`, replacing any old one.

        The old result is moved aside first, so a reader sees either the old or the
        new result and never a missing one.
        """
        destination = self._converted_root / dataset_id
        previous: Path | None = None
        if destination.exists():
            previous = Path(
                tempfile.mkdtemp(prefix=f".{dataset_id}-old-", dir=self._converted_root)
            )
            destination.rename(previous / "result")
        try:
            result.rename(destination)
        except BaseException:
            if previous is not None:
                (previous / "result").rename(destination)
            raise
        finally:
            if previous is not None:
                shutil.rmtree(previous, ignore_errors=True)
        if self._objects is not None:
            self._upload_converted(dataset_id, destination)

    def _upload_converted(self, dataset_id: str, directory: Path) -> None:
        if self._objects is None:
            return
        prefix = f"converted/{dataset_id}/"
        uploaded: set[str] = set()
        for path in sorted(p for p in directory.rglob("*") if p.is_file() and not p.is_symlink()):
            key = prefix + path.relative_to(directory).as_posix()
            self._objects.put_file(key, path)
            uploaded.add(key)
        stale = [key for key in self._objects.list(prefix) if key not in uploaded]
        self._objects.delete(stale)
        shutil.rmtree(directory, ignore_errors=True)

    def discard_staging_dir(self, staging: Path) -> None:
        shutil.rmtree(staging, ignore_errors=True)

    def _cached_objects(self) -> list[tuple[Path, str]]:
        cached: list[tuple[Path, str]] = []
        if self._upload_root.is_dir():
            cached.extend(
                (path, self._key(path))
                for path in self._upload_root.glob("*")
                if path.is_file()
                and not path.is_symlink()
                and path.suffix.lower() not in _RESERVED_SUFFIXES
            )
        projects_root = self._root / "projects"
        if projects_root.is_dir() and not projects_root.is_symlink():
            cached.extend(
                (path, self._key(path))
                for path in projects_root.glob("*/tiles/*")
                if path.is_file()
                and not path.is_symlink()
                and path.suffix.lower() in {".las", ".laz"}
            )
        return cached

    def prune_cache(self) -> int:
        """Prune old local copies already stored in the object store."""
        if self._objects is None or self._cache_max_bytes is None:
            return 0
        files = [(path, key, path.stat()) for path, key in self._cached_objects()]
        total = sum(stat.st_size for _, _, stat in files)
        if total <= self._cache_max_bytes:
            return 0
        remote = self._objects.list("uploads/")
        remote.update(self._objects.list("projects/"))
        freed = 0
        now = time.time()
        for path, key, stat in sorted(files, key=lambda item: item[2].st_mtime):
            if total - freed <= self._cache_max_bytes:
                break
            if now - stat.st_mtime < _PRUNE_GRACE_SECONDS:
                continue
            if remote.get(key) != stat.st_size:
                continue
            path.unlink(missing_ok=True)
            freed += stat.st_size
        return freed
