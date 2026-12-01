from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from app.core.errors import ErrorResponse
from app.services.annotations import AnnotationService

router = APIRouter(prefix="/api")

MAX_ATTRIBUTES = 32

Coordinate = Annotated[float, Field(allow_inf_nan=False)]
AttributeValue = Annotated[str, Field(max_length=256)] | int | float | bool | None


class AnnotationCreate(BaseModel):
    """A marked position in the dataset CRS, with a label."""

    model_config = ConfigDict(extra="forbid")

    x: Coordinate
    y: Coordinate
    z: Coordinate
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    attributes: dict[Annotated[str, Field(max_length=64)], AttributeValue] | None = (
        Field(
            default=None,
            max_length=MAX_ATTRIBUTES,
            description=(
                "Values supplied by the client, for example classification and "
                "intensity at the picked point; returned unchanged"
            ),
        )
    )


class AnnotationResponse(AnnotationCreate):
    id: str
    createdAt: str


def _service(request: Request) -> AnnotationService:
    return AnnotationService(request.app.state.storage)


_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "Point cloud not found"},
}


@router.get(
    "/pointcloud/{point_cloud_id}/annotations",
    response_model=list[AnnotationResponse],
    responses=_NOT_FOUND,
)
async def list_annotations(
    point_cloud_id: str, request: Request
) -> list[dict[str, Any]]:
    return _service(request).list(point_cloud_id)


@router.post(
    "/pointcloud/{point_cloud_id}/annotations",
    response_model=AnnotationResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        **_NOT_FOUND,
        422: {"model": ErrorResponse, "description": "Invalid annotation"},
    },
)
async def create_annotation(
    point_cloud_id: str, body: AnnotationCreate, request: Request
) -> dict[str, Any]:
    return _service(request).create(point_cloud_id, body.model_dump())


@router.delete(
    "/pointcloud/{point_cloud_id}/annotations/{annotation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={
        404: {"model": ErrorResponse, "description": "Point cloud or annotation not found"},
    },
)
async def delete_annotation(
    point_cloud_id: str, annotation_id: str, request: Request
) -> Response:
    _service(request).delete(point_cloud_id, annotation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
