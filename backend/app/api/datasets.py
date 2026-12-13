from __future__ import annotations

import sqlite3
from collections.abc import AsyncIterator
from dataclasses import asdict
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Request, UploadFile, status
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from app.api.deps import require_editor
from app.core.errors import ConflictError, ErrorResponse, UnsupportedFileTypeError
from app.db import get_db
from app.services import exports as exports_service
from app.services import sites as sites_service
from app.services.datasets import DatasetService, StoredDataset
from app.services.las_metadata import LasMetadata

router = APIRouter(prefix="/api")

READ_CHUNK_BYTES = 1024 * 1024


class Bounds(BaseModel):
    minX: float
    minY: float
    minZ: float
    maxX: float
    maxY: float
    maxZ: float


class PointCloudMetadata(BaseModel):
    pointCount: int | None = None
    bounds: Bounds | None = None
    crs: str | None = None


PointCloudStatus = Literal["uploaded", "converting", "ready", "failed"]


class PointCloudResponse(BaseModel):
    id: str
    filename: str
    status: PointCloudStatus
    metadata: PointCloudMetadata


class PointCloudDetailResponse(PointCloudResponse):
    viewerUrl: str | None = None
    sourceId: str | None = None


def _metadata_response(metadata: LasMetadata) -> PointCloudMetadata:
    return PointCloudMetadata(
        pointCount=metadata.point_count,
        bounds=Bounds(**asdict(metadata.bounds)),
        crs=metadata.crs,
    )


def _detail_response(found: StoredDataset) -> PointCloudDetailResponse:
    return PointCloudDetailResponse(
        id=found.id,
        filename=found.filename,
        status=found.status,
        metadata=_metadata_response(found.metadata),
        viewerUrl=(
            f"/api/pointcloud/{found.id}/viewer/metadata.json" if found.status == "ready" else None
        ),
        sourceId=found.source_id,
    )


def _service(request: Request) -> DatasetService:
    return DatasetService(request.app.state.storage, request.app.state.job_store)


async def _read_chunks(upload: UploadFile) -> AsyncIterator[bytes]:
    while chunk := await upload.read(READ_CHUNK_BYTES):
        yield chunk


_UPLOAD_ERRORS: dict[int | str, dict[str, Any]] = {
    413: {"model": ErrorResponse, "description": "File exceeds the upload limit"},
    415: {"model": ErrorResponse, "description": "File extension is not .las or .laz"},
    422: {"model": ErrorResponse, "description": "Invalid request or point cloud"},
}


@router.post(
    "/upload",
    response_model=PointCloudResponse,
    status_code=status.HTTP_201_CREATED,
    responses=_UPLOAD_ERRORS,
    dependencies=[Depends(require_editor)],
)
async def upload_point_cloud(
    request: Request,
    file: UploadFile = File(description="LAS/LAZ point cloud file"),
) -> PointCloudResponse:
    if not file.filename:
        raise UnsupportedFileTypeError()

    service = _service(request)
    stored = await service.store_upload(file.filename, _read_chunks(file))
    return PointCloudResponse(
        id=stored.id,
        filename=stored.filename,
        status=stored.status,
        metadata=_metadata_response(stored.metadata),
    )


_POINT_CLOUD_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "Point cloud not found"},
    410: {"model": ErrorResponse, "description": "Point cloud is no longer available"},
}

_DOWNLOAD_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "LAS/LAZ file downloaded",
        "headers": {
            "Content-Disposition": {
                "description": "Attachment filename from the point-cloud record",
                "schema": {"type": "string"},
            }
        },
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
    },
    404: {"model": ErrorResponse, "description": "Point cloud not found"},
    409: {"model": ErrorResponse, "description": "Point cloud is not ready"},
    410: {"model": ErrorResponse, "description": "LAS/LAZ file is no longer available"},
    500: {"model": ErrorResponse, "description": "Unexpected server error"},
}


@router.get("/pointcloud", response_model=list[PointCloudDetailResponse])
async def list_point_clouds(request: Request) -> list[PointCloudDetailResponse]:
    return [_detail_response(found) for found in _service(request).list_all()]


@router.get(
    "/pointcloud/{point_cloud_id}",
    response_model=PointCloudDetailResponse,
    responses=_POINT_CLOUD_ERRORS,
)
async def get_point_cloud(point_cloud_id: str, request: Request) -> PointCloudDetailResponse:
    return _detail_response(_service(request).get(point_cloud_id))


_DELETE_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "Point cloud not found"},
    409: {
        "model": ErrorResponse,
        "description": "A job is running on the point cloud, or it is a site's working dataset",
    },
}


@router.delete(
    "/pointcloud/{point_cloud_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses=_DELETE_ERRORS,
    dependencies=[Depends(require_editor)],
)
async def delete_point_cloud(
    point_cloud_id: str, request: Request, db: sqlite3.Connection = Depends(get_db)
) -> Response:
    # A site's dataset is replaced by rebuilding and removed with the site.
    if sites_service.site_using_dataset(db, point_cloud_id) is not None:
        raise ConflictError("This point cloud belongs to a site; delete or rebuild the site")
    if exports_service.export_using_dataset(db, point_cloud_id) is not None:
        raise ConflictError("This point cloud belongs to an export; delete the export instead")
    _service(request).delete(point_cloud_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/pointcloud/{point_cloud_id}/download",
    response_class=FileResponse,
    responses=_DOWNLOAD_RESPONSES,
)
async def download_point_cloud(point_cloud_id: str, request: Request) -> FileResponse:
    dataset, source = _service(request).download_file(point_cloud_id)
    return FileResponse(
        source,
        media_type="application/octet-stream",
        filename=dataset.filename,
    )
