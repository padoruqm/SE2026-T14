from __future__ import annotations

import sqlite3
from collections.abc import AsyncIterator
from dataclasses import asdict
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile, status
from pydantic import BaseModel, Field

from app.api.datasets import Bounds
from app.api.deps import get_clock, require_project_lock
from app.core.clock import Clock
from app.core.errors import (
    ConflictError,
    ErrorResponse,
    NotFoundError,
    UnsupportedFileTypeError,
)
from app.db import get_db
from app.services import projects as projects_service
from app.services import sites as sites_service
from app.services import tiles as service
from app.services.tiles import Tile

router = APIRouter(prefix="/api")

READ_CHUNK_BYTES = 1024 * 1024


class OverlapResponse(BaseModel):
    id: str = Field(description="The other tile")
    fraction: float = Field(
        description="Shared area as a share of the smaller of the two tiles (0 to 1)"
    )


def _overlaps(tile: Tile) -> list[OverlapResponse]:
    return [OverlapResponse(id=o.id, fraction=o.fraction) for o in tile.overlaps]


class TileResponse(BaseModel):
    id: str
    filename: str
    sizeBytes: int
    pointCount: int
    crs: str
    bounds: Bounds
    crsMatchesProject: bool
    overlaps: list[OverlapResponse]
    layerId: str
    layerLabel: str
    createdAt: str

    @classmethod
    def from_tile(cls, tile: Tile) -> TileResponse:
        return cls(
            id=tile.id,
            filename=tile.filename,
            sizeBytes=tile.size_bytes,
            pointCount=tile.point_count,
            crs=tile.crs,
            bounds=Bounds(**asdict(tile.bounds)),
            crsMatchesProject=tile.crs_matches_project,
            overlaps=_overlaps(tile),
            layerId=tile.layer_id,
            layerLabel=tile.layer_label,
            createdAt=tile.created_at,
        )


class PolygonGeometry(BaseModel):
    type: Literal["Polygon"]
    coordinates: list[list[list[float]]] = Field(
        description="One closed ring of [lon, lat] (WGS84)"
    )


class TileFootprintProperties(BaseModel):
    kind: Literal["tile"]
    id: str
    name: str = Field(description="Original filename")
    pointCount: int
    sizeBytes: int
    crs: str
    crsMatchesProject: bool
    layerId: str
    layerLabel: str
    inDefaultLayer: bool
    overlaps: list[OverlapResponse]


class LayerFootprintProperties(BaseModel):
    kind: Literal["layer"]
    id: str
    name: str = Field(description="The layer label")
    tileCount: int
    pointCount: int
    crs: str
    areaKm2: float
    isDefault: bool


class SiteFootprintProperties(BaseModel):
    kind: Literal["site"]
    id: str
    name: str
    status: Literal["empty", "building", "ready", "stale", "failed"]
    layerId: str
    pointCount: int | None


FootprintProperties = Annotated[
    TileFootprintProperties | LayerFootprintProperties | SiteFootprintProperties,
    Field(discriminator="kind"),
]


class FootprintFeature(BaseModel):
    type: Literal["Feature"]
    geometry: PolygonGeometry
    properties: FootprintProperties


class FootprintCollection(BaseModel):
    type: Literal["FeatureCollection"]
    features: list[FootprintFeature]


_READ_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "No valid session"},
    404: {"model": ErrorResponse, "description": "Project not found"},
}
_WRITE_ERRORS: dict[int | str, dict[str, Any]] = {
    **_READ_ERRORS,
    403: {"model": ErrorResponse, "description": "The user is not an editor"},
    409: {"model": ErrorResponse, "description": "The caller does not hold the lock"},
}
_UPLOAD_ERRORS: dict[int | str, dict[str, Any]] = {
    **_WRITE_ERRORS,
    409: {
        "model": ErrorResponse,
        "description": "The caller does not hold the lock, or the tile is already there",
    },
    413: {"model": ErrorResponse, "description": "File exceeds the upload limit"},
    415: {"model": ErrorResponse, "description": "File extension is not .las or .laz"},
    422: {
        "model": ErrorResponse,
        "description": "Invalid point cloud, or the file declares no CRS",
    },
}


async def _read_chunks(upload: UploadFile) -> AsyncIterator[bytes]:
    while chunk := await upload.read(READ_CHUNK_BYTES):
        yield chunk


def _require_project(db: sqlite3.Connection, clock: Clock, project_id: str) -> None:
    projects_service.get_project(db, project_id, clock())


@router.post(
    "/projects/{project_id}/tiles",
    response_model=TileResponse,
    status_code=status.HTTP_201_CREATED,
    responses=_UPLOAD_ERRORS,
    dependencies=[Depends(require_project_lock)],
)
async def upload_tile(
    project_id: str,
    request: Request,
    file: UploadFile = File(description="LAS/LAZ tile"),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> TileResponse:
    if not file.filename:
        raise UnsupportedFileTypeError()
    tile = await service.add_tile(
        db,
        request.app.state.storage,
        project_id,
        file.filename,
        _read_chunks(file),
        clock(),
        declared_size=file.size,
    )
    return TileResponse.from_tile(tile)


@router.get(
    "/projects/{project_id}/tiles",
    response_model=list[TileResponse],
    responses=_READ_ERRORS,
)
def list_tiles(
    project_id: str,
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> list[TileResponse]:
    _require_project(db, clock, project_id)
    return [TileResponse.from_tile(tile) for tile in service.list_tiles(db, project_id)]


@router.delete(
    "/projects/{project_id}/tiles/{tile_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses=_WRITE_ERRORS,
    dependencies=[Depends(require_project_lock)],
)
def delete_tile(
    project_id: str,
    tile_id: str,
    request: Request,
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> Response:
    now = clock()
    if any(
        request.app.state.sites.is_busy(site_id)
        for site_id in sites_service.project_site_ids(db, project_id)
    ):
        raise ConflictError("A site build is still running in this project")
    if not service.remove_tile(db, request.app.state.storage, project_id, tile_id, now):
        raise NotFoundError("Tile not found")
    sites_service.mark_stale_after_tile_removed(db, project_id, tile_id, now)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/projects/{project_id}/footprints",
    response_model=FootprintCollection,
    responses=_READ_ERRORS,
)
def get_footprints(
    project_id: str,
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> dict[str, Any]:
    _require_project(db, clock, project_id)
    layers, default_layer_id = service.layer_summaries(db, project_id)
    features: list[dict[str, Any]] = [
        {
            "type": "Feature",
            "geometry": {"type": "Polygon", "coordinates": [tile.footprint]},
            "properties": {
                "kind": "tile",
                "id": tile.id,
                "name": tile.filename,
                "pointCount": tile.point_count,
                "sizeBytes": tile.size_bytes,
                "crs": tile.crs,
                "crsMatchesProject": tile.crs_matches_project,
                "layerId": tile.layer_id,
                "layerLabel": tile.layer_label,
                "inDefaultLayer": tile.layer_id == default_layer_id,
                "overlaps": [o.model_dump() for o in _overlaps(tile)],
            },
        }
        for tile in service.list_tiles(db, project_id)
    ]
    # One feature per layer: the bounding rectangle of its tiles (see
    # `layer_summaries`); this is what the map fits to.
    features += [
        {
            "type": "Feature",
            "geometry": {"type": "Polygon", "coordinates": [layer.outline]},
            "properties": {
                "kind": "layer",
                "id": layer.id,
                "name": layer.label,
                "tileCount": layer.tile_count,
                "pointCount": layer.point_count,
                "crs": layer.crs,
                "areaKm2": layer.area_km2,
                "isDefault": layer.id == default_layer_id,
            },
        }
        for layer in layers
    ]
    features += [
        {
            "type": "Feature",
            "geometry": {"type": "Polygon", "coordinates": [site.polygon_wgs84]},
            "properties": {
                "kind": "site",
                "id": site.id,
                "name": site.name,
                "status": site.status,
                "layerId": site.layer_id,
                "pointCount": site.point_count,
            },
        }
        for site in sites_service.list_sites(db, project_id)
    ]
    return {"type": "FeatureCollection", "features": features}
