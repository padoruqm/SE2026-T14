"""Copy files from local storage to the object store.

Run `python -m app.storage.migrate` to copy files and keep local copies.
Pass `--drop-served` to remove verified local copies of converted results and exports,
then prune the upload cache to `APP_CACHE_MAX_GB`.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from app.core.config import Settings
from app.storage.local import LocalDatasetStorage

_MANAGED = ("uploads", "projects", "exports", "converted", "metadata")


def _files(root: Path) -> list[Path]:
    found: list[Path] = []
    for top in _MANAGED:
        for path in sorted((root / top).rglob("*")):
            relative = path.relative_to(root)
            if (
                path.is_file()
                and not path.is_symlink()
                and not path.name.endswith(".part")
                and not any(part.startswith(".") for part in relative.parts)
            ):
                found.append(path)
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--drop-served", action="store_true")
    args = parser.parse_args(argv)

    settings = Settings.from_environment()
    objects = settings.object_store()
    if objects is None:
        print("APP_STORAGE is not s3; nothing to migrate.", file=sys.stderr)
        return 2
    root = settings.storage_root
    remote = objects.list("")
    uploaded = skipped = 0
    for path in _files(root):
        key = path.relative_to(root).as_posix()
        size = path.stat().st_size
        if remote.get(key) == size:
            skipped += 1
            continue
        objects.put_file(key, path)
        remote[key] = size
        uploaded += 1
        print(f"uploaded {key} ({size:,} bytes)")
    print(f"{uploaded} uploaded, {skipped} already in the bucket")

    if args.drop_served:
        freed = 0
        for top in ("converted", "exports"):
            for path in _files(root):
                if path.relative_to(root).parts[0] != top:
                    continue
                key = path.relative_to(root).as_posix()
                if remote.get(key) == path.stat().st_size:
                    freed += path.stat().st_size
                    path.unlink()
        converted = root / "converted"
        if converted.is_dir():
            for directory in sorted(converted.glob("*"), reverse=True):
                if directory.is_dir() and not any(p.is_file() for p in directory.rglob("*")):
                    shutil.rmtree(directory)
        storage = LocalDatasetStorage(
            root,
            settings.max_upload_bytes,
            objects,
            settings.cache_max_bytes,
        )
        freed += storage.prune_cache()
        print(f"{freed:,} bytes of local copies dropped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
