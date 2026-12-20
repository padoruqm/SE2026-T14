"""Administration (admins only): accounts, sessions, acting as another user, the server's load
and storage, the running jobs, and the audit log. Every change here lands in the audit log."""

from __future__ import annotations

import os
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.api.deps import current_user, get_clock, require_admin
from app.core.clock import Clock, from_iso, to_iso
from app.core.errors import ConflictError, InvalidRequestError, NotFoundError
from app.db import get_db, transaction
from app.services import auth
from app.services.auth import SESSION_COOKIE, User

router = APIRouter(prefix="/api/admin")

Username = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_.-]+$"
    ),
]
Password = Annotated[str, StringConstraints(min_length=1, max_length=200)]
RoleName = Literal["admin", "editor", "viewer"]
ONLINE_SECONDS = 65


class Account(BaseModel):
    id: str
    username: str
    role: RoleName
    disabled: bool
    createdAt: str
    lastSeenAt: str | None
    online: bool
    sessions: int
    editing: str | None = Field(description="The project whose lock the account holds")
    contributions: int = Field(description="Projects, sites, exports and annotations made")


class AccountCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: Username
    role: RoleName
    password: Password


class AccountUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: RoleName | None = None
    disabled: bool | None = None
    password: Password | None = None


class ActAs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str


class Disk(BaseModel):
    totalBytes: int
    usedBytes: int
    freeBytes: int


class StorageUse(BaseModel):
    name: str
    projectId: str | None
    bytes: int


class JobInfo(BaseModel):
    id: str
    type: str
    target: str
    state: str
    progress: int | None


class ServerInfo(BaseModel):
    cpuCount: int
    load: list[float] = Field(description="Load average over 1, 5 and 15 minutes")
    memoryTotalBytes: int | None
    memoryAvailableBytes: int | None
    processMemoryBytes: int | None
    uptimeSeconds: float
    disk: Disk
    storage: list[StorageUse] = Field(description="Space taken per project, and the rest")
    jobs: list[JobInfo]


class AuditEntry(BaseModel):
    id: int
    at: str
    actor: str | None
    actingAs: str | None
    action: str
    targetType: str | None
    targetId: str | None
    targetName: str | None
    projectId: str | None
    projectName: str | None = Field(
        description="The project the target is in (its last known name once deleted)"
    )
    status: int
    detail: str | None


def _role_columns(role: RoleName) -> tuple[str, int]:
    return ("viewer", 0) if role == "viewer" else ("editor", 1 if role == "admin" else 0)


def _account(db: sqlite3.Connection, user_id: str, now) -> Account:  # type: ignore[no-untyped-def]
    row = db.execute(
        "SELECT u.*, "
        "(SELECT COUNT(*) FROM sessions s WHERE s.user_id = u.id AND s.expires_at > ?) AS session_count, "
        "(SELECT p.name FROM project_locks l JOIN projects p ON p.id = l.project_id "
        " WHERE l.user_id = u.id AND l.expires_at > ?) AS editing, "
        "(SELECT COUNT(*) FROM projects WHERE created_by = u.id) + "
        "(SELECT COUNT(*) FROM sites WHERE created_by = u.id) + "
        "(SELECT COUNT(*) FROM exports WHERE created_by = u.id) + "
        "(SELECT COUNT(*) FROM annotations WHERE created_by = u.id) AS contributions "
        "FROM users u WHERE u.id = ?",
        (to_iso(now), to_iso(now), user_id),
    ).fetchone()
    if row is None:
        raise NotFoundError("Account not found")
    seen = row["last_seen_at"]
    return Account(
        id=row["id"],
        username=row["username"],
        role="admin" if row["is_admin"] else row["role"],
        disabled=bool(row["disabled"]),
        createdAt=row["created_at"],
        lastSeenAt=seen,
        online=bool(seen) and (now - from_iso(seen)).total_seconds() < ONLINE_SECONDS,
        sessions=row["session_count"],
        editing=row["editing"],
        contributions=row["contributions"],
    )


def _user_id(db: sqlite3.Connection, user_id: str) -> sqlite3.Row:
    row = db.execute(
        "SELECT id, username, is_admin FROM users WHERE id = ? AND password_hash != '!'", (user_id,)
    ).fetchone()
    if row is None:
        raise NotFoundError("Account not found")
    return row


def _end_sessions(db: sqlite3.Connection, user_id: str) -> None:
    with transaction(db):
        db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        db.execute("DELETE FROM project_locks WHERE user_id = ?", (user_id,))


@router.get("/users", response_model=list[Account])
def list_accounts(
    _: User = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> list[Account]:
    ids = [
        r["id"]
        for r in db.execute("SELECT id FROM users WHERE password_hash != '!' ORDER BY username")
    ]
    now = clock()
    return [_account(db, user_id, now) for user_id in ids]


@router.post("/users", response_model=Account, status_code=status.HTTP_201_CREATED)
def create_account(
    body: AccountCreate,
    _: User = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> Account:
    if db.execute("SELECT 1 FROM users WHERE username = ?", (body.username,)).fetchone():
        raise ConflictError("That username is taken")
    if body.role == "admin":
        raise ConflictError("There is only one admin account")
    role, is_admin = _role_columns(body.role)
    user_id = f"usr_{os.urandom(16).hex()}"
    now = clock()
    with transaction(db):
        db.execute(
            "INSERT INTO users (id, username, password_hash, role, created_at, is_admin) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                user_id,
                body.username,
                auth.hash_password(body.password),
                role,
                to_iso(now),
                is_admin,
            ),
        )
    return _account(db, user_id, now)


@router.patch("/users/{user_id}", response_model=Account)
def update_account(
    user_id: str,
    body: AccountUpdate,
    admin: User = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> Account:
    row = _user_id(db, user_id)
    # One admin account, which keeps its role and stays enabled.
    if row["is_admin"] and ((body.role is not None and body.role != "admin") or body.disabled):
        raise ConflictError("The admin account keeps its role and cannot be disabled")
    if not row["is_admin"] and body.role == "admin":
        raise ConflictError("There is only one admin account")
    with transaction(db):
        if body.role is not None:
            role, is_admin = _role_columns(body.role)
            db.execute(
                "UPDATE users SET role = ?, is_admin = ? WHERE id = ?", (role, is_admin, user_id)
            )
        if body.password is not None:
            db.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (auth.hash_password(body.password), user_id),
            )
        if body.disabled is not None:
            db.execute("UPDATE users SET disabled = ? WHERE id = ?", (int(body.disabled), user_id))
    # A new password, a lost right or a disabled account ends the account's sessions.
    if body.password is not None or body.disabled or body.role is not None:
        if user_id != admin.id:
            _end_sessions(db, user_id)
    return _account(db, user_id, clock())


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def delete_account(
    user_id: str,
    admin: User = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
) -> Response:
    row = _user_id(db, user_id)
    if user_id == admin.id:
        raise ConflictError("You cannot delete your own account")
    if row["is_admin"]:
        raise ConflictError("The admin account cannot be deleted")
    try:
        with transaction(db):
            db.execute(
                "DELETE FROM sessions WHERE user_id = ? OR acting_as = ?", (user_id, user_id)
            )
            db.execute("DELETE FROM project_locks WHERE user_id = ?", (user_id,))
            db.execute("DELETE FROM users WHERE id = ?", (user_id,))
    except sqlite3.IntegrityError as exc:
        raise ConflictError(
            "This account made projects, sites, exports or annotations: disable it instead"
        ) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/users/{user_id}/sessions", status_code=status.HTTP_204_NO_CONTENT, response_class=Response
)
def end_account_sessions(
    user_id: str,
    admin: User = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
) -> Response:
    """Sign the account out everywhere (and release the project lock it holds)."""
    _user_id(db, user_id)
    if user_id == admin.id:
        raise ConflictError("Sign yourself out with Log out")
    _end_sessions(db, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/impersonate", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def start_acting_as(
    body: ActAs,
    request: Request,
    admin: User = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
) -> Response:
    """Act as another account in this session: its rights, every change logged as the admin
    acting as it."""
    row = db.execute(
        "SELECT id, disabled FROM users WHERE username = ? AND password_hash != '!'",
        (body.username,),
    ).fetchone()
    if row is None:
        raise NotFoundError("Account not found")
    if row["id"] == admin.id:
        raise InvalidRequestError(["body", "username"], "That is you")
    if row["disabled"]:
        raise ConflictError("That account is disabled")
    auth.set_acting_as(db, request.cookies.get(SESSION_COOKIE) or "", row["id"])
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/impersonate", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def stop_acting_as(
    request: Request,
    _: User = Depends(require_admin),
    user: User = Depends(current_user),
    db: sqlite3.Connection = Depends(get_db),
) -> Response:
    # The acted user's project lock stays theirs; it expires on its own if left.
    auth.set_acting_as(db, request.cookies.get(SESSION_COOKIE) or "", None)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


_STORAGE_CACHE: dict[str, tuple[float, list[StorageUse]]] = {}


def _storage_use(db: sqlite3.Connection, storage: Any, root: Path) -> list[StorageUse]:
    """Bytes per project (tiles, built sites, exports) and the rest; kept for a minute.
    Counted in the object store when there is one, else on the local disk."""
    cached = _STORAGE_CACHE.get(str(root))
    if cached and time.monotonic() - cached[0] < 60:
        return cached[1]
    sizes: dict[str, int] = storage.usage()

    def under(prefix: str) -> int:
        return sum(size for key, size in sizes.items() if key.startswith(prefix))

    uses: list[StorageUse] = []
    counted = 0
    for project in db.execute("SELECT id, name FROM projects ORDER BY name"):
        size = under(f"projects/{project['id']}/")
        for (dataset_id,) in db.execute(
            "SELECT dataset_id FROM sites WHERE project_id = ? AND dataset_id IS NOT NULL",
            (project["id"],),
        ):
            size += under(f"converted/{dataset_id}/") + under(f"uploads/{dataset_id}.")
        for (export_id,) in db.execute(
            "SELECT id FROM exports WHERE project_id = ?", (project["id"],)
        ):
            size += under(f"exports/{export_id}.")
        uses.append(StorageUse(name=project["name"], projectId=project["id"], bytes=size))
        counted += size
    everything = sum(sizes.values())
    uses.append(
        StorageUse(
            name="Other (deleted projects' exports, database, leftovers)",
            projectId=None,
            bytes=max(0, everything - counted),
        )
    )
    _STORAGE_CACHE[str(root)] = (time.monotonic(), uses)
    return uses


def _meminfo() -> tuple[int | None, int | None]:
    try:
        values = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, _, rest = line.partition(":")
            values[key] = int(rest.strip().split()[0]) * 1024
        return values.get("MemTotal"), values.get("MemAvailable")
    except OSError:
        return None, None


def _process_memory() -> int | None:
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) * 1024
    except OSError:
        pass
    return None


_STARTED = time.monotonic()


@router.get("/server", response_model=ServerInfo)
def server_info(
    request: Request,
    _: User = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
) -> ServerInfo:
    root: Path = request.app.state.settings.storage_root
    disk = shutil.disk_usage(root)
    total, available = _meminfo()
    try:
        load = list(os.getloadavg())
    except OSError:
        load = []
    store = request.app.state.job_store
    jobs = [
        JobInfo(
            id=job.id,
            type=job.type,
            target=job.point_cloud_id,
            state=str(job.state),
            progress=job.progress,
        )
        for job in store.active()
    ]
    return ServerInfo(
        cpuCount=os.cpu_count() or 1,
        load=load,
        memoryTotalBytes=total,
        memoryAvailableBytes=available,
        processMemoryBytes=_process_memory(),
        uptimeSeconds=time.monotonic() - _STARTED,
        disk=Disk(totalBytes=disk.total, usedBytes=disk.used, freeBytes=disk.free),
        storage=_storage_use(db, request.app.state.storage, root),
        jobs=jobs,
    )


AssetKind = Literal["tile", "site", "export", "point cloud", "other"]


class Asset(BaseModel):
    kind: AssetKind
    id: str
    name: str
    projectId: str | None
    projectName: str | None
    sizeBytes: int = Field(description="Bytes stored for it (all its files)")
    files: int = Field(description="Stored files (an octree counts each of its files)")
    status: str | None = Field(
        description="Site status, export format, or `missing` / `unreferenced`"
    )
    detail: str | None
    createdBy: str | None
    createdAt: str | None
    link: str | None = Field(description="Where the app shows it")


def _asset_key(key: str) -> tuple[str, str] | None:
    """(group, id) of a stored key: a tile, an export, or a dataset (upload, record, octree)."""
    parts = key.split("/")
    if len(parts) == 4 and parts[0] == "projects" and parts[2] == "tiles":
        return "tile", parts[3].rsplit(".", 1)[0]
    if len(parts) == 2 and parts[0] == "exports":
        return "export", parts[1].rsplit(".", 1)[0]
    if len(parts) == 2 and parts[0] in ("uploads", "metadata"):
        return "dataset", parts[1].rsplit(".", 1)[0]
    if len(parts) >= 3 and parts[0] == "converted":
        return ("export", parts[1]) if parts[1].startswith("exp_") else ("dataset", parts[1])
    return None


@router.get("/assets", response_model=list[Asset])
def list_assets(
    request: Request,
    _: User = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
) -> list[Asset]:
    """Everything stored: tiles, sites (their built data), exports (and their 3D views),
    point clouds no site uses, and the database; with their sizes in storage."""
    storage = request.app.state.storage
    sizes: dict[tuple[str, str], list[int]] = {}
    others: list[tuple[str, int]] = []
    for key, size in storage.usage().items():
        if key == "app.db" or key.startswith("app.db"):
            continue
        group = _asset_key(key)
        if group is None:
            others.append((key, size))
        else:
            sizes.setdefault(group, []).append(size)

    def stored(group: str, asset_id: str | None) -> tuple[int, int]:
        found = sizes.pop((group, asset_id), []) if asset_id else []
        return sum(found), len(found)

    projects = {r["id"]: r["name"] for r in db.execute("SELECT id, name FROM projects")}
    users = {r["id"]: r["username"] for r in db.execute("SELECT id, username FROM users")}
    assets: list[Asset] = []
    for r in db.execute("SELECT id, project_id, filename, created_at, layer_label FROM tiles"):
        size, files = stored("tile", r["id"])
        assets.append(
            Asset(
                kind="tile",
                id=r["id"],
                name=r["filename"],
                projectId=r["project_id"],
                projectName=projects.get(r["project_id"]),
                sizeBytes=size,
                files=files,
                status=None if files else "missing",
                detail=f"Survey {r['layer_label']}",
                createdBy=None,
                createdAt=r["created_at"],
                link=f"/?project={r['project_id']}&focus=tile:{r['id']}",
            )
        )
    for r in db.execute(
        "SELECT id, project_id, name, status, dataset_id, point_count, created_by, created_at "
        "FROM sites"
    ):
        size, files = stored("dataset", r["dataset_id"])
        points = f"{r['point_count']:,} points" if r["point_count"] else "not built"
        assets.append(
            Asset(
                kind="site",
                id=r["id"],
                name=r["name"],
                projectId=r["project_id"],
                projectName=projects.get(r["project_id"]),
                sizeBytes=size,
                files=files,
                status=r["status"],
                detail=points,
                createdBy=users.get(r["created_by"]),
                createdAt=r["created_at"],
                link=f"/projects/{r['project_id']}/sites/{r['id']}",
            )
        )
    for r in db.execute(
        "SELECT e.id, e.project_id, e.project_name, e.site_name, e.filename, e.format, "
        "e.created_by, e.created_at, "
        "EXISTS (SELECT 1 FROM projects p WHERE p.id = e.project_id) AS project_alive, "
        "EXISTS (SELECT 1 FROM sites s WHERE s.id = e.site_id) AS site_alive FROM exports e"
    ):
        size, files = stored("export", r["id"])
        orphan = (
            "orphan: project deleted"
            if not r["project_alive"]
            else "orphan: site deleted"
            if not r["site_alive"]
            else None
        )
        assets.append(
            Asset(
                kind="export",
                id=r["id"],
                name=r["filename"],
                projectId=r["project_id"] if r["project_alive"] else None,
                projectName=r["project_name"],
                sizeBytes=size,
                files=files,
                status=r["format"] if files else "missing",
                detail=", ".join(
                    x
                    for x in (
                        f"site {r['site_name']}",
                        orphan,
                        "3D view prepared" if files > 1 else None,
                    )
                    if x
                ),
                createdBy=users.get(r["created_by"]),
                createdAt=r["created_at"],
                link=f"/exports/{r['id']}",
            )
        )
    # Stored data nothing points at any more: datasets of the old upload pages, leftovers.
    for (group, asset_id), found in sorted(sizes.items()):
        record = storage.read_record(asset_id) if group == "dataset" else None
        assets.append(
            Asset(
                kind="point cloud" if group == "dataset" else group,  # type: ignore[arg-type]
                id=asset_id,
                name=str((record or {}).get("filename") or asset_id),
                projectId=None,
                projectName=None,
                sizeBytes=sum(found),
                files=len(found),
                status="unreferenced",
                detail="Stored, but no site, tile or export uses it",
                createdBy=None,
                createdAt=(record or {}).get("created_at"),
                link=None,
            )
        )
    for key, size in sorted(others):
        assets.append(
            Asset(
                kind="other",
                id=key,
                name=key,
                projectId=None,
                projectName=None,
                sizeBytes=size,
                files=1,
                status="unreferenced",
                detail="A file outside the known layout",
                createdBy=None,
                createdAt=None,
                link=None,
            )
        )
    database = request.app.state.db_path
    if Path(database).is_file():
        assets.append(
            Asset(
                kind="other",
                id="app.db",
                name="Database (accounts, projects, sites, log)",
                projectId=None,
                projectName=None,
                sizeBytes=Path(database).stat().st_size,
                files=1,
                status=None,
                detail="SQLite, on the server disk",
                createdBy=None,
                createdAt=None,
                link=None,
            )
        )
    return assets


@router.get("/audit", response_model=list[AuditEntry])
def audit_log(
    _: User = Depends(require_admin),
    db: sqlite3.Connection = Depends(get_db),
    user: str | None = Query(default=None, description="Actor or acted user"),
    q: str | None = Query(default=None, description="Text in the action or the target name"),
    failed: bool = False,
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[AuditEntry]:
    where, values = [], []
    if user:
        where.append("(l.actor = ? OR l.acting_as = ?)")
        values += [user, user]
    if q:
        where.append("(l.action LIKE ? OR l.target_name LIKE ?)")
        values += [f"%{q}%", f"%{q}%"]
    if failed:
        where.append("l.status >= 400")
    rows = db.execute(
        "SELECT l.*, COALESCE(p.name, (SELECT o.target_name FROM audit_log o"
        " WHERE o.target_type = 'project' AND o.target_id = l.project_id"
        " AND o.target_name IS NOT NULL ORDER BY o.id DESC LIMIT 1)) AS project_name"
        " FROM audit_log l LEFT JOIN projects p ON p.id = l.project_id"
        + (f" WHERE {' AND '.join(where)}" if where else "")
        + " ORDER BY l.id DESC LIMIT ?",
        (*values, limit),
    ).fetchall()
    return [
        AuditEntry(
            id=r["id"],
            at=r["at"],
            actor=r["actor"],
            actingAs=r["acting_as"],
            action=r["action"],
            targetType=r["target_type"],
            targetId=r["target_id"],
            targetName=r["target_name"],
            projectId=r["project_id"],
            projectName=r["project_name"],
            status=r["status"],
            detail=r["detail"],
        )
        for r in rows
    ]
