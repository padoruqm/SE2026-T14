from __future__ import annotations

import io
import sqlite3
import zipfile
from collections.abc import Iterator
from dataclasses import asdict
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app.api.datasets import Bounds
from app.api.deps import current_user, ensure_project_lock, get_clock, require_editor
from app.api.jobs import JobResponse
from app.core.clock import Clock
from app.core.errors import ErrorResponse, GoneError, InvalidRequestError, NotFoundError
from app.db import get_db
from app.services import exports as service
from app.services.auth import User
from app.services.exports import Export
from app.storage.local import StoredFile
from app.storage.objects import ObjectStore
from app.storage.responses import read_stored, stored_response

router = APIRouter(prefix="/api")


class ExportResponse(BaseModel):
    id: str
    projectId: str
    projectName: str
    siteId: str
    siteName: str
    filename: str
    format: Literal["las", "laz"]
    sizeBytes: int
    pointCount: int
    bounds: Bounds
    crs: str | None
    classesKept: list[int] | None
    recipe: dict[str, Any]
    note: str | None
    hidden: bool
    createdBy: str
    createdAt: str
    downloadUrl: str
    polygon: list[list[float]] | None = Field(
        description="The site's closed WGS84 ring [[lon, lat], ...] at export time; "
        "null when it is not known (exported before it was recorded, site gone)"
    )
    polygonCrs: list[list[float]] | None = Field(
        description="The same ring in the site CRS (`crs`)"
    )
    layerId: str | None
    layerLabel: str | None = Field(description="The survey layer the site was built from")
    extentSource: Literal["export", "site"] | None = Field(
        description="`export`: recorded by the export; `site`: copied later from the "
        "site (it may have moved since); null: unknown"
    )
    siteDeleted: bool = Field(description="The site it was made from no longer exists")
    projectDeleted: bool = Field(description="Its project no longer exists")
    viewerUrl: str | None = Field(
        description="The 3D view of the file once prepared (POST .../viewer), else null"
    )

    @classmethod
    def from_export(cls, export: Export, viewer_ready: bool = False) -> ExportResponse:
        return cls(
            id=export.id,
            projectId=export.project_id,
            projectName=export.project_name,
            siteId=export.site_id,
            siteName=export.site_name,
            filename=export.filename,
            format=export.format,  # type: ignore[arg-type]
            sizeBytes=export.size_bytes,
            pointCount=export.point_count,
            bounds=Bounds(**asdict(export.bounds)),
            crs=export.crs,
            classesKept=export.classes_kept,
            recipe=export.recipe,
            note=export.note,
            hidden=export.hidden,
            createdBy=export.created_by,
            createdAt=export.created_at,
            downloadUrl=f"/api/exports/{export.id}/download",
            polygon=export.polygon_wgs84,
            polygonCrs=export.polygon_crs,
            layerId=export.layer_id,
            layerLabel=export.layer_label,
            extentSource=export.extent_source,  # type: ignore[arg-type]
            siteDeleted=export.site_deleted,
            projectDeleted=export.project_deleted,
            viewerUrl=f"/api/exports/{export.id}/viewer/metadata.json" if viewer_ready else None,
        )


class ExportUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hidden: StrictBool


_READ_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "No valid session"},
    404: {"model": ErrorResponse, "description": "Export not found"},
    500: {"model": ErrorResponse, "description": "Unexpected server error"},
}
_WRITE_ERRORS: dict[int | str, dict[str, Any]] = {
    **_READ_ERRORS,
    403: {"model": ErrorResponse, "description": "The user is not an editor"},
    409: {"model": ErrorResponse, "description": "The caller does not hold the project lock"},
}
_DOWNLOAD_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "The exported LAS/LAZ file",
        "headers": {
            "Content-Disposition": {
                "description": "Attachment with the export filename",
                "schema": {"type": "string"},
            }
        },
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
    },
    206: {"description": "Part of the file (Range request)"},
    **_READ_ERRORS,
    410: {"model": ErrorResponse, "description": "The file is no longer available"},
}


def _visible(db: sqlite3.Connection, user: User, export_id: str) -> Export:
    """An export the user may see: viewers never see hidden ones."""
    export = service.get_export(db, export_id)
    if export.hidden and user.role != "editor":
        raise NotFoundError("Export not found")
    return export


def _editable(db: sqlite3.Connection, clock: Clock, user: User, export_id: str) -> Export:
    export = service.get_export(db, export_id)
    # The lock of its project while the project exists; after the project is
    # deleted, being an editor is enough.
    if service.project_exists(db, export.project_id):
        ensure_project_lock(db, clock, user, export.project_id)
    return export


@router.get(
    "/exports",
    response_model=list[ExportResponse],
    responses={401: _READ_ERRORS[401], 500: _READ_ERRORS[500]},
)
def list_exports(
    request: Request,
    projectId: str | None = None,
    siteId: str | None = None,
    includeHidden: bool = False,
    user: User = Depends(current_user),
    db: sqlite3.Connection = Depends(get_db),
) -> list[ExportResponse]:
    """Newest first. `includeHidden` only counts for editors."""
    viewed = request.app.state.storage.converted_ids()
    return [
        ExportResponse.from_export(export, export.id in viewed)
        for export in service.list_exports(
            db, projectId, siteId, includeHidden and user.role == "editor"
        )
    ]


class _Chunks(io.RawIOBase):
    """A write-only stream that hands what was written to the response, chunk by chunk."""

    def __init__(self) -> None:
        self.parts: list[bytes] = []

    def writable(self) -> bool:
        return True

    def write(self, data: Any) -> int:
        self.parts.append(bytes(data))
        return len(data)

    def take(self) -> bytes:
        out = b"".join(self.parts)
        self.parts.clear()
        return out


def _zip_stream(
    files: list[tuple[str, StoredFile]], objects: ObjectStore | None
) -> Iterator[bytes]:
    # Stored, not deflated: LAZ is compressed already and LAS barely gains for the CPU cost.
    sink = _Chunks()
    with zipfile.ZipFile(sink, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
        for name, stored in files:
            with archive.open(name, "w", force_zip64=True) as target:
                for block in read_stored(stored, objects):
                    target.write(block)
                    yield sink.take()
            yield sink.take()
    yield sink.take()


@router.get("/exports/archive", response_class=StreamingResponse, responses=_DOWNLOAD_RESPONSES)
def download_archive(
    ids: str,
    request: Request,
    user: User = Depends(current_user),
    db: sqlite3.Connection = Depends(get_db),
) -> StreamingResponse:
    """Several exports in one ZIP: `ids` is a comma-separated list."""
    wanted = [i for i in dict.fromkeys(ids.split(",")) if i]
    if not wanted or len(wanted) > 500:
        raise InvalidRequestError(["query", "ids"], "Give between 1 and 500 export ids")
    storage = request.app.state.storage
    files: list[tuple[str, StoredFile]] = []
    used: set[str] = set()
    for export_id in wanted:
        export = _visible(db, user, export_id)
        stored = storage.export_file(export.id, f".{export.format}")
        if stored is None:
            raise GoneError(f"The file of {export.filename} is no longer available")
        name = export.filename
        if name in used:
            name = f"{export.id}_{name}"
        used.add(name)
        files.append((name, stored))
    return StreamingResponse(
        _zip_stream(files, storage.objects),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="pce-exports.zip"'},
    )


@router.get("/exports/{export_id}", response_model=ExportResponse, responses=_READ_ERRORS)
def get_export(
    export_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: sqlite3.Connection = Depends(get_db),
) -> ExportResponse:
    export = _visible(db, user, export_id)
    return ExportResponse.from_export(export, request.app.state.storage.has_converted(export.id))


@router.post(
    "/exports/{export_id}/viewer",
    response_model=JobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses={**_READ_ERRORS, 410: _DOWNLOAD_RESPONSES[410]},
)
async def prepare_export_view(
    export_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: sqlite3.Connection = Depends(get_db),
) -> JobResponse:
    """Prepare the read-only 3D view of the export's own file (once; later calls return
    a finished job). Open to viewers: it changes nothing but a cache."""
    export = _visible(db, user, export_id)
    job = request.app.state.sites.start_export_view(export.id, f".{export.format}")
    return JobResponse.from_job(job)


@router.get(
    "/exports/{export_id}/viewer/{path:path}",
    response_class=FileResponse,
    responses=_READ_ERRORS,
    include_in_schema=False,
)
def get_export_viewer_file(
    export_id: str,
    path: str,
    request: Request,
    user: User = Depends(current_user),
    db: sqlite3.Connection = Depends(get_db),
) -> Response:
    export = _visible(db, user, export_id)
    storage = request.app.state.storage
    file = storage.converted_file(export.id, path)
    if file is None:
        raise NotFoundError("Viewer file not found")
    return stored_response(request, file, storage.objects)


@router.get(
    "/exports/{export_id}/download",
    response_class=FileResponse,
    responses=_DOWNLOAD_RESPONSES,
)
def download_export(
    export_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: sqlite3.Connection = Depends(get_db),
) -> Response:
    export = _visible(db, user, export_id)
    storage = request.app.state.storage
    stored = storage.export_file(export.id, f".{export.format}")
    if stored is None:
        raise GoneError("The export file is no longer available")
    return stored_response(
        request, stored, storage.objects, "application/octet-stream", export.filename
    )


@router.patch("/exports/{export_id}", response_model=ExportResponse, responses=_WRITE_ERRORS)
def update_export(
    export_id: str,
    body: ExportUpdate,
    user: User = Depends(require_editor),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> ExportResponse:
    _editable(db, clock, user, export_id)
    return ExportResponse.from_export(service.set_hidden(db, export_id, body.hidden))


@router.delete(
    "/exports/{export_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses=_WRITE_ERRORS,
)
def delete_export(
    export_id: str,
    request: Request,
    user: User = Depends(require_editor),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> Response:
    export = _editable(db, clock, user, export_id)
    service.delete_export(db, export.id)
    request.app.state.storage.discard_export(export.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
