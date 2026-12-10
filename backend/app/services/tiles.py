from __future__ import annotations

import json
import sqlite3
from collections.abc import AsyncIterator
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import PurePosixPath
from uuid import uuid4

from app.core.clock import to_iso
from app.core.errors import (
    ConflictError,
    CrsRequiredError,
    FileTooLargeError,
    InvalidPointCloudError,
    UnsupportedFileTypeError,
)
from app.db import transaction
from app.services.datasets import ALLOWED_SUFFIXES, HeaderInspector, sanitize_filename
from app.services.footprints import (
    MIN_OVERLAP_FRACTION,
    footprint_wgs84,
    overlap_fraction,
    ring_area_km2,
    ring_bounds,
)
from app.services.las_metadata import LasBounds
from app.services.tile_layers import LayerTile, default_layer, derive_layers, survey_key
from app.storage.local import LocalDatasetStorage, UploadTooLargeError


@dataclass(frozen=True, slots=True)
class Overlap:
    id: str
    fraction: float


@dataclass(frozen=True, slots=True)
class LayerSummary:
    id: str
    label: str
    tile_count: int
    point_count: int
    crs: str
    area_km2: float
    bounds_wgs84: list[float]
    outline: list[list[float]]


@dataclass(frozen=True, slots=True)
class Tile:
    id: str
    project_id: str
    filename: str
    size_bytes: int
    point_count: int
    bounds: LasBounds
    crs: str
    footprint: list[list[float]]
    crs_matches_project: bool
    overlaps: list[Overlap]
    survey_key: str
    layer_id: str
    layer_label: str
    created_at: str


_TILE_COLUMNS = (
    "id, project_id, filename, size_bytes, point_count, "
    "min_x, min_y, min_z, max_x, max_y, max_z, crs, footprint_wgs84, "
    "crs_matches_project, overlaps, survey_key, layer_id, layer_label, created_at"
)


def _tile(row: sqlite3.Row) -> Tile:
    return Tile(
        id=row["id"],
        project_id=row["project_id"],
        filename=row["filename"],
        size_bytes=row["size_bytes"],
        point_count=row["point_count"],
        bounds=LasBounds(
            row["min_x"], row["min_y"], row["min_z"], row["max_x"], row["max_y"], row["max_z"]
        ),
        crs=row["crs"],
        footprint=json.loads(row["footprint_wgs84"]),
        crs_matches_project=bool(row["crs_matches_project"]),
        overlaps=[Overlap(o["id"], o["fraction"]) for o in json.loads(row["overlaps"])],
        survey_key=row["survey_key"],
        layer_id=row["layer_id"],
        layer_label=row["layer_label"],
        created_at=row["created_at"],
    )


def list_tiles(connection: sqlite3.Connection, project_id: str) -> list[Tile]:
    rows = connection.execute(
        f"SELECT {_TILE_COLUMNS} FROM tiles WHERE project_id = ? ORDER BY created_at, rowid",
        (project_id,),
    ).fetchall()
    return [_tile(row) for row in rows]


def get_tile(connection: sqlite3.Connection, project_id: str, tile_id: str) -> Tile | None:
    row = connection.execute(
        f"SELECT {_TILE_COLUMNS} FROM tiles WHERE project_id = ? AND id = ?",
        (project_id, tile_id),
    ).fetchone()
    return _tile(row) if row else None


def has_duplicate(
    connection: sqlite3.Connection, project_id: str, filename: str, size_bytes: int
) -> bool:
    row = connection.execute(
        "SELECT 1 FROM tiles WHERE project_id = ? AND filename = ? AND size_bytes = ?",
        (project_id, filename, size_bytes),
    ).fetchone()
    return row is not None


def _duplicate_error(filename: str) -> ConflictError:
    return ConflictError(f"{filename} is already in this project (same name and size)")


def _write_overlaps(connection: sqlite3.Connection, tile_id: str, overlaps: list[Overlap]) -> None:
    connection.execute(
        "UPDATE tiles SET overlaps = ? WHERE id = ?",
        (json.dumps([{"id": o.id, "fraction": o.fraction} for o in overlaps]), tile_id),
    )


def _link_overlaps(connection: sqlite3.Connection, new: Tile) -> None:
    """Measure the new tile against every other tile of the project and record
    each pair above MIN_OVERLAP_FRACTION on both sides."""
    for other in list_tiles(connection, new.project_id):
        if other.id == new.id:
            continue
        fraction = overlap_fraction(new.footprint, other.footprint)
        if fraction > MIN_OVERLAP_FRACTION:
            fraction = round(fraction, 6)
            _write_overlaps(connection, other.id, [*other.overlaps, Overlap(new.id, fraction)])
            new = replace(new, overlaps=[*new.overlaps, Overlap(other.id, fraction)])
    _write_overlaps(connection, new.id, new.overlaps)


def _rebuild_layers(connection: sqlite3.Connection, project_id: str, now: datetime) -> None:
    """Derive the layers again from the stored tiles, then set every tile's
    layer, `crs_matches_project` and the project CRS (the CRS of the default
    layer; null without tiles)."""
    tiles = list_tiles(connection, project_id)
    layers = derive_layers(
        [LayerTile(t.id, t.crs, t.survey_key) for t in tiles],
        {t.id: {o.id: o.fraction for o in t.overlaps} for t in tiles},
    )
    chosen = default_layer(
        layers,
        {t.id: ring_area_km2(t.footprint) for t in tiles},
        {t.id: t.point_count for t in tiles},
    )
    project_crs = chosen.crs if chosen else None
    by_id = {t.id: t for t in tiles}
    for layer in layers:
        for tile_id in layer.tile_ids:
            tile = by_id[tile_id]
            matches = tile.crs == project_crs
            if (tile.layer_id, tile.layer_label, tile.crs_matches_project) != (
                layer.id,
                layer.label,
                matches,
            ):
                connection.execute(
                    "UPDATE tiles SET layer_id = ?, layer_label = ?, "
                    "crs_matches_project = ? WHERE id = ?",
                    (layer.id, layer.label, int(matches), tile_id),
                )
    connection.execute(
        "UPDATE projects SET crs = ?, updated_at = ? WHERE id = ?",
        (project_crs, to_iso(now), project_id),
    )


def layer_summaries(
    connection: sqlite3.Connection, project_id: str
) -> tuple[list[LayerSummary], str | None]:
    """The project's layers in upload order, and the id of the default one
    (largest total footprint area, then most points)."""
    return summarize_layers(list_tiles(connection, project_id))


def list_all_tiles(connection: sqlite3.Connection) -> dict[str, list[Tile]]:
    """Every tile, grouped by project, in upload order (one query)."""
    rows = connection.execute(
        f"SELECT {_TILE_COLUMNS} FROM tiles ORDER BY created_at, rowid"
    ).fetchall()
    grouped: dict[str, list[Tile]] = {}
    for row in rows:
        tile = _tile(row)
        grouped.setdefault(tile.project_id, []).append(tile)
    return grouped


def summarize_layers(tiles: list[Tile]) -> tuple[list[LayerSummary], str | None]:
    """`layer_summaries` for tiles already read (one project, upload order)."""
    layers = derive_layers(
        [LayerTile(t.id, t.crs, t.survey_key) for t in tiles],
        {t.id: {o.id: o.fraction for o in t.overlaps} for t in tiles},
    )
    by_id = {t.id: t for t in tiles}
    area = {t.id: ring_area_km2(t.footprint) for t in tiles}
    summaries: list[LayerSummary] = []
    for layer in layers:
        members = [by_id[tile_id] for tile_id in layer.tile_ids]
        bounds = [t.bounds for t in members]
        # The layer outline is the bounding rectangle of its tiles in the
        # layer's own CRS, reprojected to WGS84 (not a true union outline).
        outline = footprint_wgs84(
            LasBounds(
                min(b.minX for b in bounds),
                min(b.minY for b in bounds),
                min(b.minZ for b in bounds),
                max(b.maxX for b in bounds),
                max(b.maxY for b in bounds),
                max(b.maxZ for b in bounds),
            ),
            layer.crs,
        )
        summaries.append(
            LayerSummary(
                id=layer.id,
                label=layer.label,
                tile_count=len(members),
                point_count=sum(t.point_count for t in members),
                crs=layer.crs,
                area_km2=sum(area[t.id] for t in members),
                bounds_wgs84=ring_bounds(outline),
                outline=outline,
            )
        )
    chosen = default_layer(layers, area, {t.id: t.point_count for t in tiles})
    return summaries, chosen.id if chosen else None


async def add_tile(
    connection: sqlite3.Connection,
    storage: LocalDatasetStorage,
    project_id: str,
    filename: str,
    chunks: AsyncIterator[bytes],
    now: datetime,
    declared_size: int | None = None,
) -> Tile:
    """Store an uploaded LAS/LAZ as a tile of the project.

    A later tile in another CRS is kept, with `crs_matches_project` false when
    it differs from the project CRS (the CRS of the default layer): real survey
    folders mix datums (GDA94 and GDA2020), and each footprint uses the tile's
    own CRS so the map stays right. Overlaps and layers are updated; nothing is
    kept when any step fails.
    """
    safe_filename = sanitize_filename(filename)
    suffix = PurePosixPath(safe_filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise UnsupportedFileTypeError()
    if declared_size is not None and has_duplicate(
        connection, project_id, safe_filename, declared_size
    ):
        raise _duplicate_error(safe_filename)

    tile_id = f"tile_{uuid4().hex}"
    inspector = HeaderInspector()
    try:
        _, size = await storage.save_tile(project_id, tile_id, suffix, inspector.stream(chunks))
    except UploadTooLargeError as exc:
        raise FileTooLargeError() from exc

    try:
        metadata = inspector.metadata
        if metadata is None:
            raise InvalidPointCloudError()
        if metadata.crs is None:
            raise CrsRequiredError()
        footprint = footprint_wgs84(metadata.bounds, metadata.crs)

        with transaction(connection):
            if has_duplicate(connection, project_id, safe_filename, size):
                raise _duplicate_error(safe_filename)
            bounds = metadata.bounds
            connection.execute(
                "INSERT INTO tiles (id, project_id, filename, size_bytes, point_count, "
                "min_x, min_y, min_z, max_x, max_y, max_z, crs, footprint_wgs84, "
                "stored_path, crs_matches_project, overlaps, survey_key, layer_id, "
                "layer_label, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, '[]', ?, '', '', ?)",
                (
                    tile_id,
                    project_id,
                    safe_filename,
                    size,
                    metadata.point_count,
                    bounds.minX,
                    bounds.minY,
                    bounds.minZ,
                    bounds.maxX,
                    bounds.maxY,
                    bounds.maxZ,
                    metadata.crs,
                    json.dumps(footprint),
                    f"projects/{project_id}/tiles/{tile_id}{suffix}",
                    survey_key(safe_filename, metadata.crs, metadata.creation_year),
                    to_iso(now),
                ),
            )
            inserted = get_tile(connection, project_id, tile_id)
            assert inserted is not None
            _link_overlaps(connection, inserted)
            _rebuild_layers(connection, project_id, now)
    except BaseException:
        storage.discard_tile(project_id, tile_id)
        raise

    tile = get_tile(connection, project_id, tile_id)
    assert tile is not None
    return tile


def remove_tile(
    connection: sqlite3.Connection,
    storage: LocalDatasetStorage,
    project_id: str,
    tile_id: str,
    now: datetime,
) -> bool:
    """Delete a tile, its file and its mention in the other tiles' overlaps,
    then derive the layers and the project CRS again (the CRS is unset when no
    tile is left). Returns False when the tile does not exist."""
    with transaction(connection):
        deleted = connection.execute(
            "DELETE FROM tiles WHERE project_id = ? AND id = ?", (project_id, tile_id)
        ).rowcount
        if not deleted:
            return False
        for other in list_tiles(connection, project_id):
            kept = [o for o in other.overlaps if o.id != tile_id]
            if len(kept) != len(other.overlaps):
                _write_overlaps(connection, other.id, kept)
        _rebuild_layers(connection, project_id, now)
    storage.discard_tile(project_id, tile_id)
    return True
