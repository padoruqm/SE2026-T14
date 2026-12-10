from __future__ import annotations

import sqlite3
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.api.deps import get_clock, require_editor, require_project_lock
from app.core.clock import Clock, to_iso
from app.core.errors import ConflictError, ErrorResponse, NotFoundError
from app.db import get_db
from app.services import projects as service
from app.services import sites as sites_service
from app.services.auth import User
from app.services.datasets import DatasetService
from app.services.projects import Lock, Project, ProjectStats, Thumbnail

router = APIRouter(prefix="/api")

ProjectName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
ProjectStatus = Literal["draft", "active", "paused"]


class LockResponse(BaseModel):
    heldBy: str
    expiresAt: str

    @classmethod
    def from_lock(cls, lock: Lock) -> LockResponse:
        return cls(heldBy=lock.held_by, expiresAt=to_iso(lock.expires_at))


class LayerResponse(BaseModel):
    id: str
    label: str
    tileCount: int
    pointCount: int
    crs: str
    areaKm2: float
    bounds_wgs84: list[float] = Field(
        description="[west, south, east, north] in degrees (WGS84)",
        min_length=4,
        max_length=4,
    )


Ring = list[list[float]]


class SiteStatusCounts(BaseModel):
    empty: int
    building: int
    ready: int
    stale: int
    failed: int


class ProjectStatsResponse(BaseModel):
    pointCount: int = Field(description="Points in all tiles of all layers")
    areaKm2: float = Field(
        description="Area of the default layer (the largest survey; others overlap it)"
    )
    siteStatusCounts: SiteStatusCounts
    exportCount: int = Field(description="Exports not hidden (also for editors)")
    latestExportAt: str | None
    annotationCount: int
    lastActivityAt: str = Field(
        description="Latest of the project update, tile uploads, site changes, "
        "exports and annotation changes"
    )

    @classmethod
    def from_stats(cls, stats: ProjectStats) -> ProjectStatsResponse:
        return cls(
            pointCount=stats.point_count,
            areaKm2=stats.area_km2,
            siteStatusCounts=SiteStatusCounts(**stats.site_status_counts),
            exportCount=stats.export_count,
            latestExportAt=stats.latest_export_at,
            annotationCount=stats.annotation_count,
            lastActivityAt=stats.last_activity_at or "",
        )


class ThumbnailTileResponse(BaseModel):
    ring: Ring = Field(description="Closed WGS84 ring [[lon, lat], ...]")
    inDefaultLayer: bool


class ThumbnailSiteResponse(BaseModel):
    ring: Ring = Field(description="Closed WGS84 ring [[lon, lat], ...]")
    status: Literal["empty", "building", "ready", "stale", "failed"]


class ThumbnailResponse(BaseModel):
    bounds: list[float] | None = Field(
        description="[west, south, east, north] of tiles and sites; null when empty",
    )
    tiles: list[ThumbnailTileResponse]
    sites: list[ThumbnailSiteResponse]

    @classmethod
    def from_thumbnail(cls, thumbnail: Thumbnail) -> ThumbnailResponse:
        return cls(
            bounds=thumbnail.bounds,
            tiles=[
                ThumbnailTileResponse(ring=t.ring, inDefaultLayer=t.in_default_layer)
                for t in thumbnail.tiles
            ],
            sites=[
                ThumbnailSiteResponse(ring=s.ring, status=s.status)  # type: ignore[arg-type]
                for s in thumbnail.sites
            ],
        )


class ProjectResponse(BaseModel):
    id: str
    name: str
    crs: str | None
    status: ProjectStatus
    tileCount: int
    siteCount: int
    createdAt: str
    updatedAt: str
    createdBy: str = Field(description="Username of the creator")
    lock: LockResponse | None
    layers: list[LayerResponse]
    defaultLayerId: str | None
    stats: ProjectStatsResponse
    thumbnail: ThumbnailResponse
    color: str | None = Field(default=None, description="#rrggbb on the map; null: palette")
    sortOrder: int | None = None
    note: str | None = None

    @classmethod
    def from_project(cls, project: Project) -> ProjectResponse:
        return cls(
            id=project.id,
            name=project.name,
            crs=project.crs,
            status=project.status,  # type: ignore[arg-type]
            tileCount=project.tile_count,
            siteCount=project.site_count,
            createdAt=project.created_at,
            updatedAt=project.updated_at,
            createdBy=project.created_by,
            lock=LockResponse.from_lock(project.lock) if project.lock else None,
            layers=[
                LayerResponse(
                    id=layer.id,
                    label=layer.label,
                    tileCount=layer.tile_count,
                    pointCount=layer.point_count,
                    crs=layer.crs,
                    areaKm2=layer.area_km2,
                    bounds_wgs84=layer.bounds_wgs84,
                )
                for layer in project.layers
            ],
            defaultLayerId=project.default_layer_id,
            stats=ProjectStatsResponse.from_stats(project.stats),
            thumbnail=ThumbnailResponse.from_thumbnail(project.thumbnail),
            color=project.color,
            sortOrder=project.sort_order,
            note=project.note,
        )


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ProjectName


class ProjectAppearance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    color: Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")] | None


class ProjectOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ids: list[str] = Field(max_length=1000)


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ProjectName | None = None
    status: ProjectStatus | None = None
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] | None = None


_READ_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "No valid session"},
    404: {"model": ErrorResponse, "description": "Project not found"},
}
_WRITE_ERRORS: dict[int | str, dict[str, Any]] = {
    **_READ_ERRORS,
    403: {"model": ErrorResponse, "description": "The user is not an editor"},
    409: {"model": ErrorResponse, "description": "The caller does not hold the lock"},
    422: {"model": ErrorResponse, "description": "Invalid request"},
}
_LOCK_ERRORS: dict[int | str, dict[str, Any]] = {
    **_READ_ERRORS,
    403: {"model": ErrorResponse, "description": "Not an editor, or not the holder"},
    409: {"model": ErrorResponse, "description": "Locked by another editor"},
}


@router.get("/projects", response_model=list[ProjectResponse], responses={401: _READ_ERRORS[401]})
def list_projects(
    db: sqlite3.Connection = Depends(get_db), clock: Clock = Depends(get_clock)
) -> list[ProjectResponse]:
    return [ProjectResponse.from_project(p) for p in service.list_projects(db, clock())]


@router.post(
    "/projects",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: _READ_ERRORS[401],
        403: _WRITE_ERRORS[403],
        422: _WRITE_ERRORS[422],
    },
)
def create_project(
    body: ProjectCreate,
    user: User = Depends(require_editor),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> ProjectResponse:
    return ProjectResponse.from_project(service.create_project(db, body.name, user, clock()))


@router.put(
    "/projects/order",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={k: v for k, v in _WRITE_ERRORS.items() if k not in (404, 409)},
)
def order_projects(
    body: ProjectOrder,
    user: User = Depends(require_editor),
    db: sqlite3.Connection = Depends(get_db),
) -> Response:
    """The shared order of the projects list (cosmetic: editors, no lock)."""
    service.set_order(db, body.ids)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put(
    "/projects/{project_id}/appearance",
    response_model=ProjectResponse,
    responses={k: v for k, v in _WRITE_ERRORS.items() if k != 409},
)
def set_project_appearance(
    project_id: str,
    body: ProjectAppearance,
    user: User = Depends(require_editor),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> ProjectResponse:
    """The project's colour on the map (cosmetic: editors, no lock)."""
    return ProjectResponse.from_project(service.set_color(db, project_id, body.color, clock()))


@router.get("/projects/{project_id}", response_model=ProjectResponse, responses=_READ_ERRORS)
def get_project(
    project_id: str,
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> ProjectResponse:
    return ProjectResponse.from_project(service.get_project(db, project_id, clock()))


@router.patch(
    "/projects/{project_id}",
    response_model=ProjectResponse,
    responses=_WRITE_ERRORS,
    dependencies=[Depends(require_project_lock)],
)
def update_project(
    project_id: str,
    body: ProjectUpdate,
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> ProjectResponse:
    return ProjectResponse.from_project(
        service.update_project(db, project_id, clock(), body.name, body.status, body.note)
    )


@router.delete(
    "/projects/{project_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={k: v for k, v in _WRITE_ERRORS.items() if k != 422},
    dependencies=[Depends(require_project_lock)],
)
def delete_project(
    project_id: str, request: Request, db: sqlite3.Connection = Depends(get_db)
) -> Response:
    site_ids = sites_service.project_site_ids(db, project_id)
    if any(request.app.state.sites.is_busy(site_id) for site_id in site_ids):
        raise ConflictError("A site build is still running in this project")
    dataset_ids = sites_service.project_dataset_ids(db, project_id)
    if any(request.app.state.job_store.has_any_active(dataset_id) for dataset_id in dataset_ids):
        raise ConflictError("A job is still running on a site's dataset")
    service.delete_project(db, project_id, request.app.state.settings.storage_root)
    request.app.state.storage.discard_project(project_id)
    datasets = DatasetService(request.app.state.storage, request.app.state.job_store)
    for dataset_id in dataset_ids:
        try:
            datasets.delete(dataset_id)
        except NotFoundError:
            pass
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/projects/{project_id}/lock", response_model=LockResponse, responses=_LOCK_ERRORS)
def acquire_lock(
    project_id: str,
    request: Request,
    user: User = Depends(require_editor),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> LockResponse:
    ttl = request.app.state.settings.lock_ttl_seconds
    return LockResponse.from_lock(service.acquire_lock(db, project_id, user, clock(), ttl))


@router.post(
    "/projects/{project_id}/lock/heartbeat",
    response_model=LockResponse,
    responses=_LOCK_ERRORS,
)
def heartbeat_lock(
    project_id: str,
    request: Request,
    user: User = Depends(require_editor),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> LockResponse:
    ttl = request.app.state.settings.lock_ttl_seconds
    return LockResponse.from_lock(service.heartbeat_lock(db, project_id, user, clock(), ttl))


@router.delete(
    "/projects/{project_id}/lock",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses=_LOCK_ERRORS,
)
def release_lock(
    project_id: str,
    user: User = Depends(require_editor),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> Response:
    service.release_lock(db, project_id, user, clock())
    return Response(status_code=status.HTTP_204_NO_CONTENT)
