from __future__ import annotations

import base64
import binascii
from dataclasses import asdict

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.datasets import Bounds
from app.core.errors import InvalidRequestError
from app.services.inspect import inspect_headers

router = APIRouter(prefix="/api")

MAX_FILES = 2000
MAX_HEAD_BYTES = 1024 * 1024


class InspectFile(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    size: int | None = Field(default=None, ge=0)
    head: str = Field(description="Base64 of the file's first bytes up to its point data")


class InspectRequest(BaseModel):
    files: list[InspectFile] = Field(max_length=MAX_FILES)


class InspectOverlap(BaseModel):
    index: int
    fraction: float


class InspectedFileResponse(BaseModel):
    index: int
    name: str
    sizeBytes: int | None
    status: str
    error: str | None
    pointCount: int | None
    crs: str | None
    bounds: Bounds | None
    footprint: list[list[float]] | None
    layerId: str | None
    layerLabel: str | None
    overlaps: list[InspectOverlap]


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


@router.post("/inspect", response_model=InspectResponse)
def inspect_files(body: InspectRequest) -> InspectResponse:
    """Footprints, overlaps and survey layers of local files from their LAS headers
    only (the browser sends each file's first bytes); nothing is stored."""
    items: list[tuple[str, int | None, bytes]] = []
    for position, item in enumerate(body.files):
        try:
            head = base64.b64decode(item.head, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise InvalidRequestError(["body", "files", position, "head"], "Not base64") from exc
        if len(head) > MAX_HEAD_BYTES:
            raise InvalidRequestError(["body", "files", position, "head"], "Header too long")
        items.append((item.name, item.size, head))
    files, layers = inspect_headers(items)
    return InspectResponse(
        files=[
            InspectedFileResponse(
                index=f.index,
                name=f.name,
                sizeBytes=f.size_bytes,
                status=f.status,
                error=f.error,
                pointCount=f.point_count,
                crs=f.crs,
                bounds=Bounds(**asdict(f.bounds)) if f.bounds else None,
                footprint=f.footprint,
                layerId=f.layer_id,
                layerLabel=f.layer_label,
                overlaps=[InspectOverlap(index=i, fraction=fr) for i, fr in f.overlaps],
            )
            for f in files
        ],
        layers=[
            InspectedLayerResponse(
                id=layer.id,
                label=layer.label,
                crs=layer.crs,
                fileIndexes=layer.file_indexes,
                pointCount=layer.point_count,
                areaKm2=layer.area_km2,
                isDefault=layer.is_default,
            )
            for layer in layers
        ],
    )
