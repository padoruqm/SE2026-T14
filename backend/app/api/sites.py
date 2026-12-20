from __future__ import annotations

import sqlite3
from dataclasses import asdict
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.api.datasets import Bounds
from app.api.deps import ensure_project_lock, get_clock, require_editor, require_project_lock
from app.api.jobs import JobResponse
from app.core.clock import Clock
from app.core.errors import ConflictError, ErrorResponse, InvalidRequestError, NotFoundError
from app.db import get_db
from app.services import projects as projects_service
from app.services import sites as service
from app.services.auth import User
from app.services.crop_polygon import MAX_POLYGON_VERTICES
from app.services.datasets import DatasetService
from app.services.recipe import RecipeError, validate_recipe
from app.services.sites import Site

router = APIRouter(prefix="/api")

SiteName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
SiteStatus = Literal["empty", "building", "ready", "stale", "failed"]
_Coordinate = Annotated[float, Field(strict=True, allow_inf_nan=False)]
_Vertex = Annotated[list[_Coordinate], Field(min_length=2, max_length=2)]
_Polygon = Annotated[list[_Vertex], Field(min_length=3, max_length=MAX_POLYGON_VERTICES + 1)]


class SiteResponse(BaseModel):
    id: str
    projectId: str
    name: str
    layerId: str
    crs: str = Field(description="The site's CRS: the CRS of its layer")
    polygon: list[list[float]] = Field(description="Closed ring of [lon, lat] (WGS84)")
    polygonCrs: list[list[float]] = Field(description="Closed ring of [x, y] in `crs`")
    status: SiteStatus
    error: str | None
    recipe: dict[str, Any] = Field(description="SPEC section 5: {version: 1, ops: [...]}")
    datasetId: str | None
    viewerUrl: str | None
    pointCount: int | None
    bounds: Bounds | None
    tileIds: list[str] = Field(description="The tiles the current dataset was built from")
    createdBy: str = Field(description="Username of the creator")
    createdAt: str
    updatedAt: str
    note: str | None = None

    @classmethod
    def from_site(cls, site: Site) -> SiteResponse:
        return cls(
            id=site.id,
            projectId=site.project_id,
            name=site.name,
            layerId=site.layer_id,
            crs=site.crs,
            polygon=site.polygon_wgs84,
            polygonCrs=site.polygon_crs,
            status=site.status,  # type: ignore[arg-type]
            error=site.error,
            recipe=site.recipe,
            datasetId=site.dataset_id,
            viewerUrl=(
                f"/api/pointcloud/{site.dataset_id}/viewer/metadata.json"
                if site.dataset_id
                else None
            ),
            pointCount=site.point_count,
            bounds=Bounds(**asdict(site.bounds)) if site.bounds else None,
            tileIds=site.tile_ids,
            createdBy=site.created_by,
            createdAt=site.created_at,
            updatedAt=site.updated_at,
            note=site.note,
        )


class SiteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: SiteName
    polygon: _Polygon = Field(
        description="Ring of [lon, lat] (WGS84); a closing vertex is optional"
    )
    layerId: str | None = Field(
        default=None, description="The survey layer to build from; default: the default layer"
    )


class SiteUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: SiteName | None = None
    polygon: _Polygon | None = None
    recipe: dict[str, Any] | None = None
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] | None = None


class ExportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["laz", "las"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None


_READ_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "No valid session"},
    404: {"model": ErrorResponse, "description": "Project or site not found"},
}
_WRITE_ERRORS: dict[int | str, dict[str, Any]] = {
    **_READ_ERRORS,
    403: {"model": ErrorResponse, "description": "The user is not an editor"},
    409: {
        "model": ErrorResponse,
        "description": "The caller does not hold the lock, or the site is busy or in conflict",
    },
    422: {"model": ErrorResponse, "description": "Invalid name, polygon, layer or recipe"},
}
_JOB_ERRORS: dict[int | str, dict[str, Any]] = {
    k: v for k, v in _WRITE_ERRORS.items() if k != 422
} | {422: {"model": ErrorResponse, "description": "Invalid request"}}


def _editable_site(db: sqlite3.Connection, clock: Clock, user: User, site_id: str) -> Site:
    site = service.get_site(db, site_id)
    ensure_project_lock(db, clock, user, site.project_id)
    return site


@router.post(
    "/projects/{project_id}/sites",
    response_model=SiteResponse,
    status_code=status.HTTP_201_CREATED,
    responses=_WRITE_ERRORS,
)
def create_site(
    project_id: str,
    body: SiteCreate,
    user: User = Depends(require_project_lock),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> SiteResponse:
    site = service.create_site(
        db, project_id, body.name, body.polygon, body.layerId, user.id, clock()
    )
    return SiteResponse.from_site(site)


@router.get(
    "/projects/{project_id}/sites", response_model=list[SiteResponse], responses=_READ_ERRORS
)
def list_sites(
    project_id: str,
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> list[SiteResponse]:
    projects_service.get_project(db, project_id, clock())
    return [SiteResponse.from_site(site) for site in service.list_sites(db, project_id)]


@router.get("/sites/{site_id}", response_model=SiteResponse, responses=_READ_ERRORS)
def get_site(site_id: str, db: sqlite3.Connection = Depends(get_db)) -> SiteResponse:
    return SiteResponse.from_site(service.get_site(db, site_id))


class SizeEstimateResponse(BaseModel):
    points: int = Field(description="Points a build holds before its recipe (estimated)")
    tiles: int = Field(description="Tiles of the survey the site covers")
    areaM2: float = Field(description="The site's area in its CRS units squared")
    level: Literal["ok", "warn", "over"] = Field(
        description="`warn`: above siteWarnPoints, slow; `over`: above siteMaxPoints, Build is refused"
    )
    warnPoints: int
    maxPoints: int


@router.get(
    "/sites/{site_id}/estimate", response_model=SizeEstimateResponse, responses=_READ_ERRORS
)
def estimate_site(
    site_id: str, request: Request, db: sqlite3.Connection = Depends(get_db)
) -> SizeEstimateResponse:
    """How big a build of the site would be, from the tiles it covers."""
    settings = request.app.state.settings
    estimate = service.estimate_size(db, service.get_site(db, site_id))
    level = (
        "over"
        if estimate.points > settings.site_max_points
        else "warn"
        if estimate.points > settings.site_warn_points
        else "ok"
    )
    return SizeEstimateResponse(
        points=estimate.points,
        tiles=estimate.tiles,
        areaM2=estimate.area_m2,
        level=level,
        warnPoints=settings.site_warn_points,
        maxPoints=settings.site_max_points,
    )


@router.patch("/sites/{site_id}", response_model=SiteResponse, responses=_WRITE_ERRORS)
def update_site(
    site_id: str,
    body: SiteUpdate,
    user: User = Depends(require_editor),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> SiteResponse:
    site = _editable_site(db, clock, user, site_id)
    recipe = None
    if body.recipe is not None:
        try:
            recipe = validate_recipe(body.recipe)
        except RecipeError as exc:
            raise InvalidRequestError(["body", "recipe", *exc.location], str(exc)) from exc
    return SiteResponse.from_site(
        service.update_site(db, site, clock(), body.name, body.polygon, recipe, body.note)
    )


@router.delete(
    "/sites/{site_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={k: v for k, v in _WRITE_ERRORS.items() if k != 422},
)
def delete_site(
    site_id: str,
    request: Request,
    user: User = Depends(require_editor),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> Response:
    site = _editable_site(db, clock, user, site_id)
    if site.status == "building" or request.app.state.sites.is_busy(site.id):
        raise ConflictError("The site is building or exporting; wait until it finishes")
    service.delete_site(db, site, clock())
    if site.dataset_id is not None:
        try:
            DatasetService(request.app.state.storage, request.app.state.job_store).delete(
                site.dataset_id
            )
        except NotFoundError:
            pass
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/sites/{site_id}/build",
    response_model=JobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses=_JOB_ERRORS,
)
async def build_site(
    site_id: str,
    request: Request,
    user: User = Depends(require_editor),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> JobResponse:
    site = _editable_site(db, clock, user, site_id)
    return JobResponse.from_job(request.app.state.sites.start_build(db, site))


@router.post(
    "/sites/{site_id}/exports",
    response_model=JobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses=_JOB_ERRORS,
)
async def export_site(
    site_id: str,
    body: ExportCreate,
    request: Request,
    user: User = Depends(require_editor),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> JobResponse:
    site = _editable_site(db, clock, user, site_id)
    job = request.app.state.sites.start_export(db, site, body.format, body.note or None, user.id)
    return JobResponse.from_job(job)
