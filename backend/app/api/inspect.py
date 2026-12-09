from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from app.core.errors import ErrorResponse
from app.services.inspect import InspectInput, inspect_files

router = APIRouter(prefix="/api")


class InspectFileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    size: int = Field(ge=0)
    head: str = Field(max_length=1_398_104)


class InspectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    files: list[InspectFileRequest] = Field(max_length=200)


class InspectedOverlap(BaseModel):
    index: int
    fraction: float


class InspectedFileResponse(BaseModel):
    index: int
    name: str
    sizeBytes: int
    status: Literal["ok", "invalid", "no_crs", "unsupported", "incomplete"]
    error: str | None
    pointCount: int | None
    crs: str | None
    footprint: list[list[float]] | None
    layerId: str | None
    layerLabel: str | None
    overlaps: list[InspectedOverlap]


class InspectedLayerResponse(BaseModel):
    id: str
    label: str
    crs: str
    fileIndexes: list[int]
    pointCount: int
    areaKm2: float
    isDefault: bool


class InspectResponse(BaseModel):
    files: list[InspectedFileResponse]
    layers: list[InspectedLayerResponse]


@router.post(
    "/inspect",
    response_model=InspectResponse,
    responses={401: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def inspect(request_body: InspectRequest, request: Request) -> dict:
    files = [
        InspectInput(name=file.name, size=file.size, head=file.head) for file in request_body.files
    ]
    return inspect_files(files, request.app.state.settings.max_upload_bytes)
