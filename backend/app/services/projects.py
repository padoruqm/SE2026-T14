from __future__ import annotations

import json
import shutil
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from app.core.clock import from_iso, to_iso
from app.core.errors import (
    LockedError,
    NotFoundError,
    NotLockHolderError,
)
from app.db import transaction
from app.services.auth import User
from app.services.footprints import ring_bounds
from app.services.tiles import LayerSummary, Tile, list_all_tiles, list_tiles, summarize_layers

_PROJECT_SELECT = (
    "SELECT p.id, p.name, p.crs, p.status, p.created_at, p.updated_at, p.color, p.sort_order, p.note, "
    "c.username AS created_by, "
    "l.user_id AS lock_user_id, l.expires_at AS lock_expires_at, "
    "h.username AS lock_holder "
    "FROM projects p JOIN users c ON c.id = p.created_by "
    "LEFT JOIN project_locks l ON l.project_id = p.id "
    "LEFT JOIN users h ON h.id = l.user_id"
)


@dataclass(frozen=True, slots=True)
class Lock:
    held_by: str
    user_id: str
    expires_at: datetime


SITE_STATUSES = ("empty", "building", "ready", "stale", "failed")
# Thumbnail coordinates are rounded to about 0.1 m.
_THUMBNAIL_DECIMALS = 6


@dataclass(frozen=True, slots=True)
class ProjectStats:
    """Totals for the projects list. `area_km2` is the default layer's area (the
    largest survey; other surveys overlap it). Hidden exports are not counted."""

    point_count: int = 0
    area_km2: float = 0.0
    site_status_counts: dict[str, int] = field(
        default_factory=lambda: dict.fromkeys(SITE_STATUSES, 0)
    )
    export_count: int = 0
    latest_export_at: str | None = None
    annotation_count: int = 0
    last_activity_at: str | None = None


@dataclass(frozen=True, slots=True)
class ThumbnailTile:
    ring: list[list[float]]
    in_default_layer: bool


@dataclass(frozen=True, slots=True)
class ThumbnailSite:
    ring: list[list[float]]
    status: str


@dataclass(frozen=True, slots=True)
class Thumbnail:
    """Tile footprints and site polygons (WGS84) for a small overview drawing."""

    bounds: list[float] | None = None
    tiles: tuple[ThumbnailTile, ...] = ()
    sites: tuple[ThumbnailSite, ...] = ()


@dataclass(frozen=True, slots=True)
class Project:
    id: str
    name: str
    crs: str | None
    status: str
    tile_count: int
    site_count: int
    created_by: str
    created_at: str
    updated_at: str
    lock: Lock | None
    layers: tuple[LayerSummary, ...] = ()
    color: str | None = None
    sort_order: int | None = None
    note: str | None = None
    default_layer_id: str | None = None
    stats: ProjectStats = field(default_factory=ProjectStats)
    thumbnail: Thumbnail = field(default_factory=Thumbnail)


@dataclass(slots=True)
class _Related:
    """What the projects list needs from the other tables, read in a fixed
    number of queries whatever the number of projects."""

    tiles: dict[str, list[Tile]]
    sites: dict[str, list[sqlite3.Row]]
    exports: dict[str, sqlite3.Row]
    annotations: dict[str, sqlite3.Row]


def _by_project(rows: list[sqlite3.Row]) -> dict[str, list[sqlite3.Row]]:
    grouped: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        grouped.setdefault(row["project_id"], []).append(row)
    return grouped


def _related(connection: sqlite3.Connection, project_id: str | None = None) -> _Related:
    where, values = ("WHERE project_id = ?", (project_id,)) if project_id else ("", ())
    if project_id:
        tiles = {project_id: list_tiles(connection, project_id)}
    else:
        tiles = list_all_tiles(connection)
    sites = connection.execute(
        f"SELECT project_id, status, polygon_wgs84, updated_at FROM sites {where} "
        "ORDER BY created_at, rowid",
        values,
    ).fetchall()
    hidden = "AND hidden = 0" if project_id else "WHERE hidden = 0"
    exports = connection.execute(
        f"SELECT project_id, COUNT(*) AS n, MAX(created_at) AS latest FROM exports "
        f"{where} {hidden} GROUP BY project_id",
        values,
    ).fetchall()
    annotations = connection.execute(
        f"SELECT project_id, COUNT(*) AS n, MAX(updated_at) AS latest FROM annotations "
        f"{where} GROUP BY project_id",
        values,
    ).fetchall()
    return _Related(
        tiles=tiles,
        sites=_by_project(sites),
        exports={row["project_id"]: row for row in exports},
        annotations={row["project_id"]: row for row in annotations},
    )


def _rounded(ring: list[list[float]]) -> list[list[float]]:
    return [[round(x, _THUMBNAIL_DECIMALS), round(y, _THUMBNAIL_DECIMALS)] for x, y in ring]


def _thumbnail(
    tiles: list[Tile], sites: list[sqlite3.Row], default_tile_ids: set[str]
) -> Thumbnail:
    tile_rings = [
        ThumbnailTile(_rounded(tile.footprint), tile.id in default_tile_ids) for tile in tiles
    ]
    site_rings = [
        ThumbnailSite(_rounded(json.loads(site["polygon_wgs84"])), site["status"]) for site in sites
    ]
    points = [p for t in tile_rings for p in t.ring] + [p for s in site_rings for p in s.ring]
    return Thumbnail(
        bounds=ring_bounds(points) if points else None,
        tiles=tuple(tile_rings),
        sites=tuple(site_rings),
    )


def _project(row: sqlite3.Row, now: datetime, related: _Related) -> Project:
    lock = None
    if row["lock_user_id"] is not None:
        expires_at = from_iso(row["lock_expires_at"])
        if expires_at > now:
            lock = Lock(row["lock_holder"], row["lock_user_id"], expires_at)
    project_id = row["id"]
    tiles = related.tiles.get(project_id, [])
    sites = related.sites.get(project_id, [])
    exports = related.exports.get(project_id)
    annotations = related.annotations.get(project_id)
    layers, default_layer_id = summarize_layers(tiles)
    default = next((layer for layer in layers if layer.id == default_layer_id), None)
    counts = dict.fromkeys(SITE_STATUSES, 0)
    for site in sites:
        counts[site["status"]] = counts.get(site["status"], 0) + 1
    activity = [
        row["updated_at"],
        *(tile.created_at for tile in tiles),
        *(site["updated_at"] for site in sites),
        exports["latest"] if exports else None,
        annotations["latest"] if annotations else None,
    ]
    stats = ProjectStats(
        point_count=sum(tile.point_count for tile in tiles),
        area_km2=default.area_km2 if default else 0.0,
        site_status_counts=counts,
        export_count=exports["n"] if exports else 0,
        latest_export_at=exports["latest"] if exports else None,
        annotation_count=annotations["n"] if annotations else 0,
        last_activity_at=max(value for value in activity if value),
    )
    default_tile_ids = {
        tile.id
        for tile in tiles
        if default_layer_id is not None and tile.layer_id == default_layer_id
    }
    return Project(
        id=project_id,
        name=row["name"],
        crs=row["crs"],
        status=row["status"],
        tile_count=len(tiles),
        site_count=len(sites),
        created_by=row["created_by"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        lock=lock,
        color=row["color"],
        sort_order=row["sort_order"],
        note=row["note"],
        layers=tuple(layers),
        default_layer_id=default_layer_id,
        stats=stats,
        thumbnail=_thumbnail(tiles, sites, default_tile_ids),
    )


def list_projects(connection: sqlite3.Connection, now: datetime) -> list[Project]:
    rows = connection.execute(
        f"{_PROJECT_SELECT} ORDER BY p.sort_order IS NULL, p.sort_order, p.created_at, p.id"
    ).fetchall()
    related = _related(connection)
    return [_project(row, now, related) for row in rows]


def get_project(connection: sqlite3.Connection, project_id: str, now: datetime) -> Project:
    row = connection.execute(f"{_PROJECT_SELECT} WHERE p.id = ?", (project_id,)).fetchone()
    if row is None:
        raise NotFoundError("Project not found")
    return _project(row, now, _related(connection, project_id))


def create_project(connection: sqlite3.Connection, name: str, user: User, now: datetime) -> Project:
    project_id = f"prj_{uuid4().hex}"
    with transaction(connection):
        connection.execute(
            "INSERT INTO projects (id, name, crs, status, created_by, created_at, updated_at) "
            "VALUES (?, ?, NULL, 'draft', ?, ?, ?)",
            (project_id, name, user.id, to_iso(now), to_iso(now)),
        )
    return get_project(connection, project_id, now)


def update_project(
    connection: sqlite3.Connection,
    project_id: str,
    now: datetime,
    name: str | None = None,
    status: str | None = None,
    note: str | None = None,
) -> Project:
    """Rename, change the status or the note ("" clears it) of a project."""
    if name is None and status is None and note is None:
        return get_project(connection, project_id, now)
    with transaction(connection):
        connection.execute(
            "UPDATE projects SET name = COALESCE(?, name), status = COALESCE(?, status), "
            "updated_at = ? WHERE id = ?",
            (name, status, to_iso(now), project_id),
        )
        if note is not None:
            connection.execute(
                "UPDATE projects SET note = ? WHERE id = ?", (note or None, project_id)
            )
    return get_project(connection, project_id, now)


def delete_project(connection: sqlite3.Connection, project_id: str, storage_root: Path) -> None:
    with transaction(connection):
        connection.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    shutil.rmtree(storage_root / "projects" / project_id, ignore_errors=True)


def _live_lock(
    connection: sqlite3.Connection, project_id: str, now: datetime
) -> sqlite3.Row | None:
    row = connection.execute(
        "SELECT l.user_id, l.acquired_at, l.expires_at, u.username "
        "FROM project_locks l JOIN users u ON u.id = l.user_id WHERE l.project_id = ?",
        (project_id,),
    ).fetchone()
    if row is None or from_iso(row["expires_at"]) <= now:
        return None
    return row


def _held_by_another(row: sqlite3.Row) -> dict[str, str]:
    return {"heldBy": row["username"], "expiresAt": row["expires_at"]}


def acquire_lock(
    connection: sqlite3.Connection,
    project_id: str,
    user: User,
    now: datetime,
    ttl_seconds: int,
) -> Lock:
    """Take the lease, or refresh it when the caller already holds it. A lease
    that has run out can be taken over; there is no force-unlock."""
    expires_at = now + timedelta(seconds=ttl_seconds)
    with transaction(connection):
        _require_project(connection, project_id)
        live = _live_lock(connection, project_id, now)
        if live is not None and live["user_id"] != user.id:
            raise LockedError(details=_held_by_another(live))
        acquired_at = live["acquired_at"] if live is not None else to_iso(now)
        connection.execute(
            "INSERT OR REPLACE INTO project_locks "
            "(project_id, user_id, acquired_at, heartbeat_at, expires_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (project_id, user.id, acquired_at, to_iso(now), to_iso(expires_at)),
        )
    return Lock(user.username, user.id, expires_at)


def heartbeat_lock(
    connection: sqlite3.Connection,
    project_id: str,
    user: User,
    now: datetime,
    ttl_seconds: int,
) -> Lock:
    """Extend a live lease the caller holds; anything else is NOT_LOCK_HOLDER
    (an expired lease must be taken again with `acquire_lock`)."""
    expires_at = now + timedelta(seconds=ttl_seconds)
    with transaction(connection):
        _require_project(connection, project_id)
        live = _live_lock(connection, project_id, now)
        if live is None or live["user_id"] != user.id:
            raise NotLockHolderError(details=_held_by_another(live) if live is not None else {})
        connection.execute(
            "UPDATE project_locks SET heartbeat_at = ?, expires_at = ? WHERE project_id = ?",
            (to_iso(now), to_iso(expires_at), project_id),
        )
    return Lock(user.username, user.id, expires_at)


def release_lock(
    connection: sqlite3.Connection, project_id: str, user: User, now: datetime
) -> None:
    """Drop the caller's lease. Releasing when nobody holds the lock is fine; a
    live lease of someone else is NOT_LOCK_HOLDER."""
    with transaction(connection):
        _require_project(connection, project_id)
        live = _live_lock(connection, project_id, now)
        if live is not None and live["user_id"] != user.id:
            raise NotLockHolderError(details=_held_by_another(live))
        connection.execute("DELETE FROM project_locks WHERE project_id = ?", (project_id,))


def check_lock_holder(
    connection: sqlite3.Connection, project_id: str, user: User, now: datetime
) -> None:
    _require_project(connection, project_id)
    live = _live_lock(connection, project_id, now)
    if live is None:
        raise LockedError("Open the project first: nobody holds its lock", details={"heldBy": None})
    if live["user_id"] != user.id:
        raise LockedError(details=_held_by_another(live))


def _require_project(connection: sqlite3.Connection, project_id: str) -> None:
    row = connection.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone()
    if row is None:
        raise NotFoundError("Project not found")


def set_color(
    connection: sqlite3.Connection, project_id: str, color: str | None, now: datetime
) -> Project:
    """Cosmetic: no lock needed, and `updated_at` stays (it is not an edit of the data)."""
    with transaction(connection):
        found = connection.execute(
            "UPDATE projects SET color = ? WHERE id = ?", (color, project_id)
        ).rowcount
    if not found:
        raise NotFoundError("Project not found")
    return get_project(connection, project_id, now)


def set_order(connection: sqlite3.Connection, project_ids: list[str]) -> None:
    """The list order: the given ids first, in that order; the others after, as they were."""
    known = [
        row["id"]
        for row in connection.execute(
            "SELECT id FROM projects ORDER BY sort_order IS NULL, sort_order, created_at, id"
        )
    ]
    wanted = [i for i in dict.fromkeys(project_ids) if i in set(known)]
    rest = [i for i in known if i not in set(wanted)]
    with transaction(connection):
        for index, project_id in enumerate(wanted + rest):
            connection.execute(
                "UPDATE projects SET sort_order = ? WHERE id = ?", (index, project_id)
            )
