from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path


class DirectoryObjectStore:
    """The object store contract backed by a directory for tests without MinIO."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.puts: list[str] = []

    def _path(self, key: str) -> Path:
        return self.root / key

    def put_file(self, key: str, path: Path) -> None:
        self.puts.append(key)
        target = self._path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)

    def get_file(self, key: str, destination: Path) -> bool:
        source = self._path(key)
        if not source.is_file():
            return False
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
        return True

    def size(self, key: str) -> int | None:
        path = self._path(key)
        return path.stat().st_size if path.is_file() else None

    def stream(
        self, key: str, start: int = 0, end: int | None = None
    ) -> Iterator[bytes]:
        data = self._path(key).read_bytes()
        yield data[start : None if end is None else end + 1]

    def list(self, prefix: str) -> dict[str, int]:
        found: dict[str, int] = {}
        for path in self.root.rglob("*"):
            key = path.relative_to(self.root).as_posix()
            if path.is_file() and key.startswith(prefix):
                found[key] = path.stat().st_size
        return found

    def delete(self, keys: list[str]) -> None:
        for key in keys:
            self._path(key).unlink(missing_ok=True)

    def read(self, key: str) -> bytes:
        return self._path(key).read_bytes()
