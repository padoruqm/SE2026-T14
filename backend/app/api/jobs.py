from __future__ import annotations

from typing import Annotated, Any, Literal, Self

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.deps import require_editor
from app.core.errors import ErrorResponse, NotFoundError
from app.jobs.store import Job, JobState
from app.services.crop_polygon import MAX_POLYGON_VERTICES

router = APIRouter(prefix="/api")


class ConvertRequest(BaseModel):
    force: bool = False


class CropBounds(BaseModel):
    # Strict: booleans and numeric strings are not numbers, and NaN/Infinity
    # (which Python's JSON parser accepts) are rejected.
    model_config = ConfigDict(strict=True, allow_inf_nan=False, extra="forbid")

    minX: float
    minY: float
    minZ: float
    maxX: float
    maxY: float
    maxZ: float


class ZRange(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False, extra="forbid")

    minZ: float
    maxZ: float


_Coordinate = Annotated[float, Field(strict=True, allow_inf_nan=False)]
_Vertex = Annotated[list[_Coordinate], Field(min_length=2, max_length=2)]


class CropRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bounds: CropBounds | None = None
    polygon: (
        Annotated[list[_Vertex], Field(min_length=3, max_length=MAX_POLYGON_VERTICES + 1)] | None
    ) = None
    mode: Literal["inside", "outside"] | None = None
    zRange: ZRange | None = None
    outputFormat: Literal["las", "laz"] = "laz"

    @model_validator(mode="after")
    def _one_region(self) -> Self:
        if (self.bounds is None) == (self.polygon is None):
            raise ValueError("Provide exactly one of bounds or polygon")
        if self.polygon is None:
            if self.mode is not None or self.zRange is not None:
                raise ValueError("mode and zRange are only allowed with a polygon")
        elif self.mode is None:
            raise ValueError("mode is required with a polygon")
        return self


class JobErrorResponse(BaseModel):
    code: str
    message: str


JobType = Literal["convert", "crop", "filter", "site-build", "export", "export-view"]


class JobResponse(BaseModel):
    id: str
    type: JobType
    state: JobState
    progress: int | None
    resultId: str | None
    error: JobErrorResponse | None

    @classmethod
    def from_job(cls, job: Job) -> JobResponse:
        return cls(
            id=job.id,
            type=job.type,  # type: ignore[arg-type]
            state=job.state,
            progress=job.progress,
            resultId=job.result_id,
            error=(
                JobErrorResponse(code=job.error.code, message=job.error.message)
                if job.error
                else None
            ),
        )


_CONVERT_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "Point cloud not found"},
    409: {"model": ErrorResponse, "description": "Already converted or converting"},
}
_CROP_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "Point cloud not found"},
    409: {"model": ErrorResponse, "description": "Point cloud has no file to crop"},
    410: {"model": ErrorResponse, "description": "Point cloud is no longer available"},
    422: {
        "model": ErrorResponse,
        "description": "Invalid bounds, polygon, height range or output format",
    },
}
_JOB_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "Job not found"},
}


@router.post(
    "/pointcloud/{point_cloud_id}/convert",
    response_model=JobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses=_CONVERT_ERRORS,
    dependencies=[Depends(require_editor)],
)
async def convert_point_cloud(
    point_cloud_id: str,
    request: Request,
    body: ConvertRequest | None = None,
) -> JobResponse:
    job = request.app.state.jobs.start(point_cloud_id, force=body.force if body else False)
    return JobResponse.from_job(job)


@router.post(
    "/pointcloud/{point_cloud_id}/crop",
    response_model=JobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses=_CROP_ERRORS,
    dependencies=[Depends(require_editor)],
)
async def crop_point_cloud(point_cloud_id: str, body: CropRequest, request: Request) -> JobResponse:
    region: dict[str, Any]
    if body.bounds is not None:
        region = {"bounds": body.bounds.model_dump()}
    else:
        region = {"polygon": body.polygon, "mode": body.mode}
        if body.zRange is not None:
            region["z_range"] = body.zRange.model_dump()
    job = request.app.state.crops.start(point_cloud_id, region, body.outputFormat)
    return JobResponse.from_job(job)


@router.get("/job/{job_id}", response_model=JobResponse, responses=_JOB_ERRORS)
async def get_job(job_id: str, request: Request) -> JobResponse:
    job = request.app.state.job_store.get(job_id)
    if job is None:
        raise NotFoundError("Job not found")
    return JobResponse.from_job(job)
