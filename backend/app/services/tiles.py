from __future__ import annotations

import sqlite3
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any
from uuid import uuid4

from app.core.clock import to_iso
from app.core.errors import (
    CrsRequiredError,
    DuplicateTileError,
    FileTooLargeError,
    InvalidPointCloudError,
    NotFoundError,
    UnsupportedFileTypeError,
)
from app.db import transaction
from app.services.footprints import project_layers
from app.services.las_metadata import (
    HEADER_PROBE_BYTES,
    LAS_SIGNATURE,
    LasMetadata,
    parse_las_metadata,
    required_head_length,
)
from app.services.tile_layers import SurveyTile, geometry_for_bounds
from app.storage.local import LocalDatasetStorage, UploadTooLargeError

ALLOWED_SUFFIXES = frozenset({".las", ".laz"})


class _HeaderInspector:
    def __init__(self) -> None:
        self.metadata: LasMetadata | None = None

    async def stream(self, chunks: AsyncIterator[bytes]) -> AsyncIterator[bytes]:
        head = bytearray()
        needed: int | None = None
        async for chunk in chunks:
            if self.metadata is not None:
                yield chunk
                continue
            head.extend(chunk)
            if len(head) >= len(LAS_SIGNATURE) and not head.startswith(LAS_SIGNATURE):
                raise InvalidPointCloudError()
            if needed is None and len(head) >= HEADER_PROBE_BYTES:
                needed = required_head_length(bytes(head))
            if needed is not None and len(head) >= needed:
                self.metadata = parse_las_metadata(bytes(head[:needed]))
                yield bytes(head)
                head.clear()
        if self.metadata is None:
            raise InvalidPointCloudError()


class TileService:
    def __init__(self, storage: LocalDatasetStorage) -> None:
        self._storage = storage

    async def create(
        self,
        connection: sqlite3.Connection,
        project_id: str,
        filename: str,
        chunks: AsyncIterator[bytes],
        now: datetime,
    ) -> dict[str, Any]:
        self._require_project(connection, project_id)
        safe_name = _sanitize_filename(filename)
        suffix = PurePosixPath(safe_name).suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            raise UnsupportedFileTypeError()
        if self._name_exists(connection, project_id, safe_name):
            raise DuplicateTileError()

        tile_id = f"tile_{uuid4().hex}"
        inspector = _HeaderInspector()
        try:
            _, size = await self._storage.save_tile(
                project_id,
                tile_id,
                suffix,
                inspector.stream(chunks),
            )
        except UploadTooLargeError as exc:
            raise FileTooLargeError() from exc

        metadata = inspector.metadata
        if metadata is None:
            self._storage.discard_tile(project_id, tile_id)
            raise InvalidPointCloudError()
        if metadata.crs is None:
            self._storage.discard_tile(project_id, tile_id)
            raise CrsRequiredError()
        try:
            geometry_for_bounds(metadata.bounds, metadata.crs)
        except ValueError as exc:
            self._storage.discard_tile(project_id, tile_id)
            raise InvalidPointCloudError("The LAS/LAZ CRS or bounds are invalid") from exc

        try:
            with transaction(connection):
                connection.execute(
                    "INSERT INTO tiles (id, project_id, filename, size_bytes, point_count, crs, "
                    "min_x, min_y, min_z, max_x, max_y, max_z, year, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        tile_id,
                        project_id,
                        safe_name,
                        size,
                        metadata.point_count,
                        metadata.crs,
                        metadata.bounds.minX,
                        metadata.bounds.minY,
                        metadata.bounds.minZ,
                        metadata.bounds.maxX,
                        metadata.bounds.maxY,
                        metadata.bounds.maxZ,
                        metadata.year,
                        to_iso(now),
                    ),
                )
                self._refresh_project(connection, project_id, now)
        except sqlite3.IntegrityError as exc:
            self._storage.discard_tile(project_id, tile_id)
            if self._name_exists(connection, project_id, safe_name):
                raise DuplicateTileError() from exc
            raise
        except BaseException:
            self._storage.discard_tile(project_id, tile_id)
            raise

        tile = SurveyTile(
            id=tile_id,
            name=safe_name,
            crs=metadata.crs,
            point_count=metadata.point_count,
            size_bytes=size,
            bounds=metadata.bounds,
            year=metadata.year,
        )
        layers = project_layers(connection, project_id)
        layer = next(layer for layer in layers if tile_id in {member.id for member in layer.tiles})
        default_layer = next((entry for entry in layers if entry.is_default), None)
        return {
            "id": tile.id,
            "filename": tile.name,
            "pointCount": tile.point_count,
            "sizeBytes": tile.size_bytes,
            "crs": tile.crs,
            "year": tile.year,
            "crsMatchesProject": default_layer is None or tile.crs == default_layer.crs,
            "layerId": layer.id,
            "layerLabel": layer.label,
        }

    def list(self, connection: sqlite3.Connection, project_id: str) -> list[dict[str, Any]]:
        self._require_project(connection, project_id)
        rows = connection.execute(
            "SELECT id, filename, size_bytes, point_count, crs, year FROM tiles "
            "WHERE project_id = ? ORDER BY created_at, filename COLLATE NOCASE, id",
            (project_id,),
        ).fetchall()
        return [
            {
                "id": row["id"],
                "filename": row["filename"],
                "sizeBytes": row["size_bytes"],
                "pointCount": row["point_count"],
                "crs": row["crs"],
                "year": row["year"],
            }
            for row in rows
        ]

    def delete(
        self, connection: sqlite3.Connection, project_id: str, tile_id: str, now: datetime
    ) -> None:
        row = connection.execute(
            "SELECT 1 FROM tiles WHERE id = ? AND project_id = ?", (tile_id, project_id)
        ).fetchone()
        if row is None:
            raise NotFoundError("Tile not found")
        self._storage.discard_tile(project_id, tile_id)
        with transaction(connection):
            connection.execute(
                "DELETE FROM tiles WHERE id = ? AND project_id = ?", (tile_id, project_id)
            )
            self._refresh_project(connection, project_id, now)

    @staticmethod
    def _require_project(connection: sqlite3.Connection, project_id: str) -> None:
        if (
            connection.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone()
            is None
        ):
            raise NotFoundError("Project not found")

    @staticmethod
    def _name_exists(connection: sqlite3.Connection, project_id: str, filename: str) -> bool:
        return (
            connection.execute(
                "SELECT 1 FROM tiles WHERE project_id = ? AND filename = ? COLLATE NOCASE",
                (project_id, filename),
            ).fetchone()
            is not None
        )

    @staticmethod
    def _refresh_project(connection: sqlite3.Connection, project_id: str, now: datetime) -> None:
        layers = project_layers(connection, project_id)
        default_layer = next((layer for layer in layers if layer.is_default), None)
        connection.execute(
            "UPDATE projects SET crs = ?, updated_at = ? WHERE id = ?",
            (default_layer.crs if default_layer else None, to_iso(now), project_id),
        )


def _sanitize_filename(filename: str) -> str:
    return PurePosixPath(PureWindowsPath(filename).name).name
