from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import uuid4

from app.core.clock import from_iso, to_iso
from app.core.errors import (
    LockedError,
    NotFoundError,
    NotLockHolderError,
)
from app.db import transaction
from app.services.auth import User
from app.services.footprints import layer_summaries, project_layers
from app.storage.local import LocalDatasetStorage

_PROJECT_SELECT = (
    "SELECT p.id, p.name, p.crs, p.status, p.created_at, p.updated_at, "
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


@dataclass(frozen=True, slots=True)
class Project:
    id: str
    name: str
    crs: str | None
    status: str
    tile_count: int
    site_count: int
    default_layer_id: str | None
    layers: list[dict[str, object]]
    created_by: str
    created_at: str
    updated_at: str
    lock: Lock | None


def _count(connection: sqlite3.Connection, table: str, project_id: str) -> int:
    # The tables belong to later migrations; until they exist the count is 0.
    try:
        row = connection.execute(
            f"SELECT COUNT(*) FROM {table} WHERE project_id = ?", (project_id,)
        ).fetchone()
    except sqlite3.OperationalError:
        return 0
    return int(row[0])


def _project(connection: sqlite3.Connection, row: sqlite3.Row, now: datetime) -> Project:
    lock = None
    if row["lock_user_id"] is not None:
        expires_at = from_iso(row["lock_expires_at"])
        if expires_at > now:
            lock = Lock(row["lock_holder"], row["lock_user_id"], expires_at)
    layers = project_layers(connection, row["id"])
    default_layer = next((layer for layer in layers if layer.is_default), None)
    return Project(
        id=row["id"],
        name=row["name"],
        crs=default_layer.crs if default_layer else row["crs"],
        status=row["status"],
        tile_count=_count(connection, "tiles", row["id"]),
        site_count=_count(connection, "sites", row["id"]),
        default_layer_id=default_layer.id if default_layer else None,
        layers=layer_summaries(layers),
        created_by=row["created_by"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        lock=lock,
    )


def list_projects(connection: sqlite3.Connection, now: datetime) -> list[Project]:
    rows = connection.execute(f"{_PROJECT_SELECT} ORDER BY p.updated_at DESC, p.id").fetchall()
    return [_project(connection, row, now) for row in rows]


def get_project(connection: sqlite3.Connection, project_id: str, now: datetime) -> Project:
    row = connection.execute(f"{_PROJECT_SELECT} WHERE p.id = ?", (project_id,)).fetchone()
    if row is None:
        raise NotFoundError("Project not found")
    return _project(connection, row, now)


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
) -> Project:
    if name is None and status is None:
        return get_project(connection, project_id, now)
    with transaction(connection):
        connection.execute(
            "UPDATE projects SET name = COALESCE(?, name), status = COALESCE(?, status), "
            "updated_at = ? WHERE id = ?",
            (name, status, to_iso(now), project_id),
        )
    return get_project(connection, project_id, now)


def delete_project(
    connection: sqlite3.Connection, project_id: str, storage: LocalDatasetStorage
) -> None:
    storage.discard_project(project_id)
    with transaction(connection):
        connection.execute("DELETE FROM projects WHERE id = ?", (project_id,))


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
