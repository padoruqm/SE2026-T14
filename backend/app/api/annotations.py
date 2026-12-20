from __future__ import annotations

import sqlite3
import unicodedata
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
)

from app.api.deps import ensure_project_lock, get_clock, require_editor, require_project_lock
from app.core.clock import Clock
from app.core.errors import ErrorResponse
from app.db import get_db
from app.services import annotation_export as export
from app.services import annotations as service
from app.services import projects as projects_service
from app.services.annotations import Annotation
from app.services.auth import User

router = APIRouter(prefix="/api")

MAX_ATTRIBUTES = 32


def _no_control_characters(allowed: str) -> Any:
    def check(value: str) -> str:
        for character in value:
            if character in allowed:
                continue
            if unicodedata.category(character) in ("Cc", "Cs") or character in "\ufffe\uffff":
                raise ValueError("Text must not contain control characters")
        return value

    return AfterValidator(check)


Title = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=120),
    _no_control_characters(""),
]
Note = Annotated[str, StringConstraints(max_length=2000), _no_control_characters("\n\r\t")]
Lon = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
Lat = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Coordinate = Annotated[float, Field(allow_inf_nan=False)]
CrsText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
SiteId = Annotated[str, StringConstraints(min_length=1, max_length=100)]
AttributeKey = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=64),
    _no_control_characters(""),
]
AttributeText = Annotated[str, StringConstraints(max_length=500), _no_control_characters("\n\r\t")]
AttributeValue = StrictBool | StrictInt | Coordinate | AttributeText | None
Attributes = Annotated[
    dict[AttributeKey, AttributeValue],
    Field(
        max_length=MAX_ATTRIBUTES,
        description="Up to 32 keys; values are text, numbers, booleans or null",
    ),
]


Kind = Literal["point", "line", "polygon"]
Vertex = Annotated[list[Coordinate | None], Field(min_length=2, max_length=3)]
LonLatVertex = Annotated[list[Coordinate], Field(min_length=2, max_length=2)]
Points = Annotated[
    list[Vertex],
    Field(
        min_length=1,
        max_length=1001,
        description="Vertices [x, y] or [x, y, z|null] in `crs` (lines and polygons)",
    ),
]
LonLat = Annotated[
    list[LonLatVertex],
    Field(
        min_length=1,
        max_length=1001,
        description="Vertices [lon, lat] in WGS84, drawn on the map (lines and polygons)",
    ),
]


class SegmentMeasurement(BaseModel):
    length2d: float = Field(description="Horizontal length")
    length3d: float | None = Field(description="Slope length; null when a z is unknown")
    dz: float | None = Field(description="Height difference, end minus start")
    slopeDeg: float | None
    slopePercent: float | None


class AnnotationMeasurements(BaseModel):
    unit: str = Field(description="Unit of the lengths (m for metres); areas are its square")
    vertexCount: int
    length2d: float | None = Field(description="Line: total horizontal length")
    length3d: float | None = Field(description="Line: total 3D length; null when a z is unknown")
    heightDiff: float | None = Field(description="Line: last z minus first z")
    segments: list[SegmentMeasurement] | None = Field(description="Line: one per segment")
    area: float | None = Field(description="Polygon: horizontal area")
    perimeter: float | None = Field(description="Polygon: horizontal perimeter")
    perimeter3d: float | None = Field(description="Polygon: 3D perimeter")

    @classmethod
    def from_dict(cls, values: dict[str, Any] | None) -> AnnotationMeasurements | None:
        if values is None:
            return None
        names = cls.model_fields
        return cls(**{name: values.get(name) for name in names})


class AnnotationResponse(BaseModel):
    id: str
    projectId: str
    siteId: str | None
    title: str
    note: str = Field(description="Empty when there is no note")
    lon: float = Field(description="WGS84 longitude")
    lat: float = Field(description="WGS84 latitude")
    x: float = Field(description="Easting in `crs`")
    y: float = Field(description="Northing in `crs`")
    z: float | None = Field(description="Height in the vertical reference of the point cloud")
    crs: str = Field(description="The CRS of x, y and z, for example EPSG:28356")
    attributes: dict[str, bool | int | float | str | None]
    createdBy: str = Field(description="Username of the author")
    createdAt: str
    updatedAt: str
    kind: Kind = Field(description="point, or a measured line or polygon")
    points: list[list[float | None]] | None = Field(
        description="Line or polygon vertices [x, y, z|null] in `crs` (a ring is open); "
        "null for points"
    )
    lonlat: list[list[float]] | None = Field(
        description="The same vertices as [lon, lat]; null for points"
    )
    measurements: AnnotationMeasurements | None = Field(
        description="Computed by the server in `crs`; null for points"
    )

    @classmethod
    def from_annotation(cls, a: Annotation) -> AnnotationResponse:
        return cls(
            id=a.id,
            projectId=a.project_id,
            siteId=a.site_id,
            title=a.title,
            note=a.note,
            lon=a.lon,
            lat=a.lat,
            x=a.x,
            y=a.y,
            z=a.z,
            crs=a.crs,
            attributes=a.attributes,
            createdBy=a.created_by,
            createdAt=a.created_at,
            updatedAt=a.updated_at,
            kind=a.kind,
            points=a.points,
            lonlat=a.lonlat,
            measurements=AnnotationMeasurements.from_dict(a.measurements),
        )


class AnnotationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title
    note: Note | None = None
    lon: Lon | None = None
    lat: Lat | None = None
    x: Coordinate | None = None
    y: Coordinate | None = None
    z: Coordinate | None = None
    crs: CrsText | None = Field(
        default=None, description="CRS of x/y/z; defaults to the project CRS"
    )
    siteId: SiteId | None = None
    attributes: Attributes | None = None
    kind: Kind | None = Field(default=None, description="Defaults to point")
    points: Points | None = None
    lonlat: LonLat | None = None


class AnnotationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title | None = None
    note: Note | None = None
    lon: Lon | None = None
    lat: Lat | None = None
    x: Coordinate | None = None
    y: Coordinate | None = None
    z: Coordinate | None = None
    attributes: Attributes | None = None
    kind: Kind | None = None
    points: Points | None = None
    lonlat: LonLat | None = None


_READ_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "No valid session"},
    404: {"model": ErrorResponse, "description": "Project not found"},
}
_WRITE_ERRORS: dict[int | str, dict[str, Any]] = {
    401: _READ_ERRORS[401],
    403: {"model": ErrorResponse, "description": "The user is not an editor"},
    404: {"model": ErrorResponse, "description": "Project or annotation not found"},
    409: {
        "model": ErrorResponse,
        "description": "LOCKED: the caller does not hold the project lock; "
        "CRS_REQUIRED: no CRS to convert the position with",
    },
    422: {"model": ErrorResponse, "description": "Invalid request"},
}
_EXPORT_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "The annotations as a KML 2.2 document or a CSV table",
        "headers": {
            "Content-Disposition": {
                "description": 'attachment; filename="<project>_annotations.kml|csv"',
                "schema": {"type": "string"},
            }
        },
        "content": {
            export.KML_MEDIA_TYPE: {"schema": {"type": "string"}},
            "text/csv": {"schema": {"type": "string"}},
        },
    },
    **_READ_ERRORS,
    422: {"model": ErrorResponse, "description": "Unknown format"},
}


@router.get(
    "/projects/{project_id}/annotations",
    response_model=list[AnnotationResponse],
    responses=_READ_ERRORS,
)
def list_annotations(
    project_id: str,
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> list[AnnotationResponse]:
    projects_service.get_project(db, project_id, clock())
    return [AnnotationResponse.from_annotation(a) for a in service.list_annotations(db, project_id)]


@router.post(
    "/projects/{project_id}/annotations",
    response_model=AnnotationResponse,
    status_code=status.HTTP_201_CREATED,
    responses=_WRITE_ERRORS,
)
def create_annotation(
    project_id: str,
    body: AnnotationCreate,
    user: User = Depends(require_project_lock),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> AnnotationResponse:
    annotation = service.create_annotation(db, project_id, user, clock(), body.model_dump())
    return AnnotationResponse.from_annotation(annotation)


@router.get(
    "/projects/{project_id}/annotations/export",
    response_class=Response,
    responses=_EXPORT_RESPONSES,
)
def export_annotations(
    project_id: str,
    format: Literal["kml", "csv"] = Query(description="kml or csv"),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> Response:
    project = projects_service.get_project(db, project_id, clock())
    annotations = service.list_annotations(db, project_id)
    if format == "kml":
        content, media_type = export.kml_document(project.name, annotations), export.KML_MEDIA_TYPE
    else:
        content, media_type = export.csv_document(annotations), export.CSV_MEDIA_TYPE
    return Response(
        content,
        media_type=media_type,
        headers={"Content-Disposition": export.content_disposition(project.name, format)},
    )


def _editable(db: sqlite3.Connection, clock: Clock, user: User, annotation_id: str) -> Annotation:
    annotation = service.get_annotation(db, annotation_id)
    ensure_project_lock(db, clock, user, annotation.project_id)
    return annotation


@router.patch(
    "/annotations/{annotation_id}",
    response_model=AnnotationResponse,
    responses=_WRITE_ERRORS,
)
def update_annotation(
    annotation_id: str,
    body: AnnotationUpdate,
    user: User = Depends(require_editor),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> AnnotationResponse:
    annotation = _editable(db, clock, user, annotation_id)
    updated = service.update_annotation(
        db, annotation, clock(), body.model_dump(exclude_unset=True)
    )
    return AnnotationResponse.from_annotation(updated)


@router.delete(
    "/annotations/{annotation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={k: v for k, v in _WRITE_ERRORS.items() if k != 422},
)
def delete_annotation(
    annotation_id: str,
    user: User = Depends(require_editor),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> Response:
    _editable(db, clock, user, annotation_id)
    service.delete_annotation(db, annotation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
