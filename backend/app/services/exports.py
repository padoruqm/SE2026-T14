from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

from app.core.clock import to_iso
from app.core.errors import NotFoundError
from app.db import transaction
from app.services.las_metadata import LasBounds, LasMetadata
from app.services.recipe import classes_kept

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True, slots=True)
class Export:
    id: str
    project_id: str
    project_name: str
    site_id: str
    site_name: str
    filename: str
    format: str
    size_bytes: int
    point_count: int
    bounds: LasBounds
    crs: str | None
    classes_kept: list[int] | None
    recipe: dict[str, Any]
    note: str | None
    hidden: bool
    created_by: str
    created_at: str
    polygon_wgs84: list[list[float]] | None = None
    polygon_crs: list[list[float]] | None = None
    layer_id: str | None = None
    layer_label: str | None = None
    extent_source: str | None = None
    # Orphans: the export outlives the site it was made from, and the project.
    site_deleted: bool = False
    project_deleted: bool = False


@dataclass(frozen=True, slots=True)
class Extent:
    """The site's polygon (both rings, closed) and survey layer at export time."""

    polygon_wgs84: list[list[float]]
    polygon_crs: list[list[float]]
    layer_id: str
    layer_label: str | None


def layer_label(
    connection: sqlite3.Connection, project_id: str, layer_id: str, tile_ids: list[str]
) -> str | None:
    """The label of a layer: from a tile still in it, else from a tile the site
    was built from (layer ids are derived again when tiles come and go)."""
    row = connection.execute(
        "SELECT layer_label FROM tiles WHERE project_id = ? AND layer_id = ? "
        "ORDER BY created_at, rowid LIMIT 1",
        (project_id, layer_id),
    ).fetchone()
    if row is None and tile_ids:
        marks = ", ".join("?" * len(tile_ids))
        row = connection.execute(
            f"SELECT layer_label FROM tiles WHERE id IN ({marks}) "
            "ORDER BY created_at, rowid LIMIT 1",
            tile_ids,
        ).fetchone()
    return row["layer_label"] if row else None


def safe_name(name: str, fallback: str = "site") -> str:
    """A name reduced to letters, digits, `.`, `_` and `-` for use in a filename."""
    return _UNSAFE.sub("-", name).strip("-.") or fallback


def export_filename(project_name: str, site_name: str, now: datetime, fmt: str) -> str:
    stamp = now.astimezone(UTC).strftime("%Y%m%d-%H%M%S")
    return f"{safe_name(project_name, 'project')}_{safe_name(site_name)}_{stamp}.{fmt}"


_SELECT = (
    "SELECT e.*, u.username AS created_by_name, "
    "NOT EXISTS (SELECT 1 FROM projects p WHERE p.id = e.project_id) AS project_deleted, "
    "NOT EXISTS (SELECT 1 FROM sites s WHERE s.id = e.site_id) AS site_deleted "
    "FROM exports e JOIN users u ON u.id = e.created_by"
)


def _ring(text: str | None) -> list[list[float]] | None:
    return json.loads(text) if text else None


def _export(row: sqlite3.Row) -> Export:
    kept = row["classes_kept"]
    return Export(
        id=row["id"],
        project_id=row["project_id"],
        project_name=row["project_name"],
        site_id=row["site_id"],
        site_name=row["site_name"],
        filename=row["filename"],
        format=row["format"],
        size_bytes=row["size_bytes"],
        point_count=row["point_count"],
        bounds=LasBounds(**json.loads(row["bounds"])),
        crs=row["crs"],
        classes_kept=json.loads(kept) if kept is not None else None,
        recipe=json.loads(row["recipe_snapshot"]),
        note=row["note"],
        hidden=bool(row["hidden"]),
        created_by=row["created_by_name"],
        created_at=row["created_at"],
        polygon_wgs84=_ring(row["polygon_wgs84"]),
        polygon_crs=_ring(row["polygon_crs"]),
        layer_id=row["layer_id"],
        layer_label=row["layer_label"],
        extent_source=row["extent_source"],
        site_deleted=bool(row["site_deleted"]),
        project_deleted=bool(row["project_deleted"]),
    )


def list_exports(
    connection: sqlite3.Connection,
    project_id: str | None = None,
    site_id: str | None = None,
    include_hidden: bool = False,
) -> list[Export]:
    """Newest first."""
    clauses, values = [], []
    if project_id is not None:
        clauses.append("e.project_id = ?")
        values.append(project_id)
    if site_id is not None:
        clauses.append("e.site_id = ?")
        values.append(site_id)
    if not include_hidden:
        clauses.append("e.hidden = 0")
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = connection.execute(
        f"{_SELECT}{where} ORDER BY e.created_at DESC, e.rowid DESC", values
    ).fetchall()
    return [_export(row) for row in rows]


def get_export(connection: sqlite3.Connection, export_id: str) -> Export:
    row = connection.execute(f"{_SELECT} WHERE e.id = ?", (export_id,)).fetchone()
    if row is None:
        raise NotFoundError("Export not found")
    return _export(row)


def insert_export(
    connection: sqlite3.Connection,
    *,
    export_id: str,
    project_id: str,
    project_name: str,
    site_id: str,
    site_name: str,
    filename: str,
    fmt: str,
    size_bytes: int,
    metadata: LasMetadata,
    recipe: dict[str, Any],
    note: str | None,
    user_id: str,
    now: datetime,
    extent: Extent | None = None,
) -> Export:
    kept = classes_kept(recipe)
    with transaction(connection):
        connection.execute(
            "INSERT INTO exports (id, project_id, project_name, site_id, site_name, "
            "filename, format, size_bytes, point_count, bounds, crs, classes_kept, "
            "recipe_snapshot, note, hidden, created_by, created_at, "
            "polygon_wgs84, polygon_crs, layer_id, layer_label, extent_source) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?)",
            (
                export_id,
                project_id,
                project_name,
                site_id,
                site_name,
                filename,
                fmt,
                size_bytes,
                metadata.point_count,
                json.dumps(asdict(metadata.bounds)),
                metadata.crs,
                json.dumps(kept) if kept is not None else None,
                json.dumps(recipe),
                note,
                user_id,
                to_iso(now),
                json.dumps(extent.polygon_wgs84) if extent else None,
                json.dumps(extent.polygon_crs) if extent else None,
                extent.layer_id if extent else None,
                extent.layer_label if extent else None,
                "export" if extent else None,
            ),
        )
    return get_export(connection, export_id)


def set_hidden(connection: sqlite3.Connection, export_id: str, hidden: bool) -> Export:
    with transaction(connection):
        connection.execute("UPDATE exports SET hidden = ? WHERE id = ?", (int(hidden), export_id))
    return get_export(connection, export_id)


def delete_export(connection: sqlite3.Connection, export_id: str) -> None:
    with transaction(connection):
        connection.execute("DELETE FROM exports WHERE id = ?", (export_id,))


def project_exists(connection: sqlite3.Connection, project_id: str) -> bool:
    row = connection.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone()
    return row is not None
