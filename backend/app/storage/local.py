from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from collections.abc import AsyncIterator, Mapping
from pathlib import Path
from typing import Any

_DATASET_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_SUFFIX = re.compile(r"\.[A-Za-z0-9]{1,8}")
_RESERVED_SUFFIXES = frozenset({".part"})


class UploadTooLargeError(ValueError):
    pass


class InvalidStorageKeyError(ValueError):
    pass


class LocalDatasetStorage:
    def __init__(self, root: Path, max_upload_bytes: int) -> None:
        self._upload_root = root / "uploads"
        self._converted_root = root / "converted"
        self._record_root = root / "metadata"
        self._max_upload_bytes = max_upload_bytes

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

        return destination, size

    def find(self, dataset_id: str) -> Path | None:
        """Return the stored upload for `dataset_id`, or None if there is none."""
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

    def discard_upload(self, dataset_id: str) -> None:
        """Delete the stored upload for `dataset_id`; unknown ids are ignored."""
        upload = self.find(dataset_id)
        if upload is not None:
            upload.unlink(missing_ok=True)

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

    def read_record(self, dataset_id: str) -> dict[str, Any] | None:
        """Return the record for `dataset_id`, or None if there is none.

        A record that exists but cannot be parsed raises ValueError: that is a
        damaged store, not a missing dataset.
        """
        if not _DATASET_ID.fullmatch(dataset_id):
            return None
        path = self._record_root / f"{dataset_id}.json"
        if path.is_symlink() or not path.is_file():
            return None
        record = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(record, dict):
            raise ValueError("Dataset record is not a JSON object")
        return record

    def list_record_ids(self) -> list[str]:
        """Return the id of every stored record, in no particular order."""
        if not self._record_root.is_dir():
            return []
        return [
            path.stem
            for path in self._record_root.glob("*.json")
            if _DATASET_ID.fullmatch(path.stem)
            and path.is_file()
            and not path.is_symlink()
        ]

    def delete_record(self, dataset_id: str) -> None:
        """Delete the record for `dataset_id`; unknown ids are ignored."""
        if not _DATASET_ID.fullmatch(dataset_id):
            return
        path = self._record_root / f"{dataset_id}.json"
        # unlink removes a symlink itself, never what it points to.
        path.unlink(missing_ok=True)

    # Annotations sit next to the record as `<id>.annotations.json`. The dot in the
    # stem keeps them out of `list_record_ids`, which only accepts dataset ids.

    def write_annotations(self, dataset_id: str, annotations: list[Any]) -> None:
        """Store the annotations of a dataset, replacing the earlier list."""
        if not _DATASET_ID.fullmatch(dataset_id):
            raise InvalidStorageKeyError("Invalid dataset id")

        self._record_root.mkdir(parents=True, exist_ok=True)
        destination = self._record_root / f"{dataset_id}.annotations.json"
        partial = self._record_root / f"{dataset_id}.annotations.json.part"
        if destination.is_symlink() or partial.is_symlink():
            raise InvalidStorageKeyError("Refusing to write through a symbolic link")

        try:
            partial.write_text(json.dumps(annotations), encoding="utf-8")
            partial.replace(destination)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise

    def read_annotations(self, dataset_id: str) -> list[Any]:
        """Return the stored annotations of a dataset; none stored is an empty list.

        A file that exists but is not a JSON list raises ValueError.
        """
        if not _DATASET_ID.fullmatch(dataset_id):
            return []
        path = self._record_root / f"{dataset_id}.annotations.json"
        if path.is_symlink() or not path.is_file():
            return []
        annotations = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(annotations, list):
            raise ValueError("Annotation file is not a JSON list")
        return annotations

    def delete_annotations(self, dataset_id: str) -> None:
        """Delete the annotations of a dataset; unknown ids are ignored."""
        if _DATASET_ID.fullmatch(dataset_id):
            (self._record_root / f"{dataset_id}.annotations.json").unlink(
                missing_ok=True
            )

    def converted_file(self, dataset_id: str, relative_path: str) -> Path | None:
        """Return a regular file inside the converted result, or None.

        Anything that could leave the result directory, a path with a null byte,
        or a symbolic link anywhere on the way counts as not found.
        """
        if not _DATASET_ID.fullmatch(dataset_id) or "\0" in relative_path:
            return None
        result = self._converted_root / dataset_id
        if result.is_symlink() or not result.is_dir():
            return None

        # Resolve the result once, so a symlink *above* it (a symlinked storage root,
        # or /var -> /private/var on macOS) is fine; only links below it are refused.
        base = result.resolve()
        target = Path(os.path.normpath(base / relative_path))
        if not target.is_relative_to(base) or Path(os.path.realpath(target)) != target:
            return None
        return target if target.is_file() else None

    def has_converted(self, dataset_id: str) -> bool:
        return (self._converted_root / dataset_id).is_dir()

    def discard_converted(self, dataset_id: str) -> None:
        """Delete the converted result for `dataset_id`; unknown ids are ignored."""
        if _DATASET_ID.fullmatch(dataset_id):
            destination = self._converted_root / dataset_id
            if not destination.is_symlink():
                shutil.rmtree(destination, ignore_errors=True)

    def new_staging_dir(self, dataset_id: str) -> Path:
        """Create an empty directory next to the results for a conversion to work in."""
        self._converted_root.mkdir(parents=True, exist_ok=True)
        return Path(
            tempfile.mkdtemp(prefix=f".{dataset_id}-", dir=self._converted_root)
        )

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

    def discard_staging_dir(self, staging: Path) -> None:
        shutil.rmtree(staging, ignore_errors=True)
