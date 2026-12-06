from __future__ import annotations

import mimetypes
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import FileResponse, StreamingResponse

from app.core.errors import ErrorResponse, NotFoundError
from app.services.datasets import DatasetService
from app.storage.local import RemoteFile
from app.storage.objects import ObjectStore

router = APIRouter(prefix="/api")

_VIEWER_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "No such viewer file"},
    410: {"model": ErrorResponse, "description": "Point cloud is no longer available"},
}


@router.get(
    "/pointcloud/{point_cloud_id}/viewer/{path:path}",
    response_class=FileResponse,
    responses=_VIEWER_ERRORS,
    include_in_schema=False,
)
async def get_viewer_file(point_cloud_id: str, path: str, request: Request) -> Response:
    storage = request.app.state.storage
    file = storage.converted_file(point_cloud_id, path)
    if file is None:
        # 404 for an unknown ID, 410 when the dataset existed but its data is gone.
        DatasetService(storage, request.app.state.job_store).get(point_cloud_id)
        raise NotFoundError("Viewer file not found")
    if isinstance(file, RemoteFile):
        return _remote_response(request, file, storage.objects)
    return FileResponse(file)


def _remote_response(request: Request, file: RemoteFile, objects: ObjectStore | None) -> Response:
    if objects is None:
        raise RuntimeError("Remote viewer file has no object store")

    start = 0
    end = file.size - 1
    status_code = 200
    headers = {"Accept-Ranges": "bytes"}
    range_header = request.headers.get("range")
    if range_header:
        byte_range = _parse_range(range_header, file.size)
        if byte_range is None:
            return Response(
                status_code=416,
                headers={"Content-Range": f"bytes */{file.size}", **headers},
            )
        start, end = byte_range
        status_code = 206
        headers["Content-Range"] = f"bytes {start}-{end}/{file.size}"

    length = max(0, end - start + 1)
    headers["Content-Length"] = str(length)
    media_type = mimetypes.guess_type(file.key)[0] or "application/octet-stream"
    body: Iterator[bytes] = objects.stream(file.key, start, end) if length else iter(())
    return StreamingResponse(
        body,
        status_code=status_code,
        media_type=media_type,
        headers=headers,
    )


def _parse_range(value: str, size: int) -> tuple[int, int] | None:
    unit, separator, requested = value.partition("=")
    if not separator or unit.strip().lower() != "bytes" or "," in requested or size <= 0:
        return None
    first, separator, last = requested.strip().partition("-")
    if not separator:
        return None
    try:
        if not first:
            suffix_length = int(last)
            if suffix_length <= 0:
                return None
            return max(size - suffix_length, 0), size - 1
        start = int(first)
        end = size - 1 if not last else int(last)
    except ValueError:
        return None
    if start < 0 or start >= size or end < start:
        return None
    return start, min(end, size - 1)
