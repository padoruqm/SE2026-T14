from __future__ import annotations

import sqlite3
from collections.abc import AsyncIterator
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile, status
from pydantic import BaseModel

from app.api.deps import get_clock, require_project_lock
from app.core.clock import Clock
from app.core.errors import ErrorResponse, UnsupportedFileTypeError
from app.db import get_db
from app.services import footprints
from app.services.projects import get_project
from app.services.tiles import TileService

READ_CHUNK_BYTES = 1024 * 1024

router = APIRouter(prefix="/api")


class TileResponse(BaseModel):
    id: str
    filename: str
    pointCount: int
    sizeBytes: int
    crs: str | None = None
    year: int | None = None
    crsMatchesProject: bool | None = None
    layerId: str | None = None
    layerLabel: str | None = None


class PolygonGeometry(BaseModel):
    type: Literal["Polygon"]
    coordinates: list[list[list[float]]]


class GeoJSONFeature(BaseModel):
    type: Literal["Feature"]
    geometry: PolygonGeometry
    properties: dict[str, Any]


class GeoJSONCollection(BaseModel):
    type: Literal["FeatureCollection"]
    features: list[GeoJSONFeature]


_TILE_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "No valid session"},
    403: {"model": ErrorResponse, "description": "Not an editor or not the lock holder"},
    404: {"model": ErrorResponse, "description": "Project or tile not found"},
    409: {"model": ErrorResponse, "description": "Duplicate filename or locked project"},
    413: {"model": ErrorResponse, "description": "File exceeds the upload limit"},
    415: {"model": ErrorResponse, "description": "Unsupported file extension"},
    422: {"model": ErrorResponse, "description": "Invalid point cloud or CRS is required"},
    500: {"model": ErrorResponse, "description": "Unexpected server error"},
}


def _service(request: Request) -> TileService:
    return TileService(request.app.state.storage)


@router.post(
    "/projects/{project_id}/tiles",
    response_model=TileResponse,
    status_code=status.HTTP_201_CREATED,
    responses=_TILE_ERRORS,
    dependencies=[Depends(require_project_lock)],
)
async def upload_tile(
    project_id: str,
    request: Request,
    file: UploadFile = File(description="LAS/LAZ tile"),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> dict[str, Any]:
    if not file.filename:
        raise UnsupportedFileTypeError()
    return await _service(request).create(
        db,
        project_id,
        file.filename,
        _read_chunks(file),
        clock(),
    )


@router.get(
    "/projects/{project_id}/tiles",
    response_model=list[TileResponse],
    responses={401: _TILE_ERRORS[401], 404: _TILE_ERRORS[404], 500: _TILE_ERRORS[500]},
)
def list_tiles(
    project_id: str,
    request: Request,
    db: sqlite3.Connection = Depends(get_db),
) -> list[dict[str, Any]]:
    return _service(request).list(db, project_id)


@router.delete(
    "/projects/{project_id}/tiles/{tile_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={key: value for key, value in _TILE_ERRORS.items() if key != 201},
    dependencies=[Depends(require_project_lock)],
)
def delete_tile(
    project_id: str,
    tile_id: str,
    request: Request,
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> Response:
    _service(request).delete(db, project_id, tile_id, clock())
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/projects/{project_id}/footprints",
    response_model=GeoJSONCollection,
    responses={401: _TILE_ERRORS[401], 404: _TILE_ERRORS[404], 500: _TILE_ERRORS[500]},
)
def get_footprints(
    project_id: str,
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> dict[str, Any]:
    get_project(db, project_id, clock())
    return footprints.feature_collection(db, project_id)


async def _read_chunks(file: UploadFile) -> AsyncIterator[bytes]:
    while chunk := await file.read(READ_CHUNK_BYTES):
        yield chunk
