"""HTTP responses for stored files, on disk or in the object store, with byte ranges
(Potree reads octree.bin and hierarchy.bin in ranges; downloads resume with them)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import quote

from fastapi import Request
from fastapi.responses import FileResponse, Response, StreamingResponse

from app.storage.local import RemoteFile, StoredFile
from app.storage.objects import ObjectStore

_RANGE = re.compile(r"bytes=(\d*)-(\d*)")


def _span(header: str | None, size: int) -> tuple[int, int] | None | bool:
    """(start, end) of a single satisfiable range, None without a usable Range header,
    False when the range cannot be satisfied."""
    match = _RANGE.fullmatch((header or "").strip())
    if not match or (not match[1] and not match[2]):
        return None
    if not match[1]:
        length = int(match[2])
        if length == 0:
            return False
        return max(0, size - length), size - 1
    start = int(match[1])
    end = min(int(match[2]), size - 1) if match[2] else size - 1
    if start >= size or end < start:
        return False
    return start, end


def stored_response(
    request: Request,
    stored: StoredFile,
    objects: ObjectStore | None,
    media_type: str | None = None,
    filename: str | None = None,
) -> Response:
    if isinstance(stored, Path):
        return FileResponse(stored, media_type=media_type, filename=filename)
    assert objects is not None
    headers = {"Accept-Ranges": "bytes"}
    if filename:
        headers["Content-Disposition"] = f"attachment; filename*=utf-8''{quote(filename)}"
    span = _span(request.headers.get("range"), stored.size)
    if span is False:
        headers["Content-Range"] = f"bytes */{stored.size}"
        return Response(status_code=416, headers=headers)
    if span is None:
        headers["Content-Length"] = str(stored.size)
        if stored.size == 0:
            return Response(b"", media_type=media_type, headers=headers)
        return StreamingResponse(objects.stream(stored.key), media_type=media_type, headers=headers)
    start, end = span
    headers["Content-Range"] = f"bytes {start}-{end}/{stored.size}"
    headers["Content-Length"] = str(end - start + 1)
    return StreamingResponse(
        objects.stream(stored.key, start, end),
        status_code=206,
        media_type=media_type,
        headers=headers,
    )


def read_stored(stored: StoredFile, objects: ObjectStore | None) -> Iterator[bytes]:
    """The whole file in blocks."""
    if isinstance(stored, Path):
        with stored.open("rb") as source:
            while block := source.read(1 << 20):
                yield block
        return
    assert objects is not None and isinstance(stored, RemoteFile)
    if stored.size:
        yield from objects.stream(stored.key)
