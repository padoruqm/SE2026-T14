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
from app.services.projects import Lock, Project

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


class ProjectResponse(BaseModel):
    id: str
    name: str
    crs: str | None
    status: ProjectStatus
    tileCount: int
    siteCount: int
    updatedAt: str
    createdBy: str = Field(description="Username of the creator")
    lock: LockResponse | None
    layers: list[LayerResponse]
    defaultLayerId: str | None

    @classmethod
    def from_project(cls, project: Project) -> ProjectResponse:
        return cls(
            id=project.id,
            name=project.name,
            crs=project.crs,
            status=project.status,  # type: ignore[arg-type]
            tileCount=project.tile_count,
            siteCount=project.site_count,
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
        )


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ProjectName


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ProjectName | None = None
    status: ProjectStatus | None = None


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
        service.update_project(db, project_id, clock(), body.name, body.status)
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
