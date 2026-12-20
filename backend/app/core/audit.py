"""The audit log: every change made through the API, who made it, and for whom when an admin
acts as someone else. A middleware writes one row per write request (successful or not), with
the target's name read before the change (so a deleted project keeps its name in the log)."""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, Request
from starlette.responses import Response

from app.core.clock import to_iso
from app.db.connection import connect
from app.services import auth

logger = logging.getLogger(__name__)

# Requests that change nothing worth keeping.
_SKIP = (
    re.compile(r"^/api/presence$"),
    re.compile(r"^/api/projects/[^/]+/lock/heartbeat$"),
    re.compile(r"^/api/inspect$"),
    # Prepares a cached 3D view; changes no data.
    re.compile(r"^/api/exports/[^/]+/viewer$"),
)

# Where the name of each kind of target lives: (table, name column, project column).
_TABLES: dict[str, tuple[str, str, str | None]] = {
    "project": ("projects", "name", "id"),
    "tile": ("tiles", "filename", "project_id"),
    "site": ("sites", "name", "project_id"),
    "export": ("exports", "filename", "project_id"),
    "annotation": ("annotations", "title", "project_id"),
    "user": ("users", "username", None),
    "point cloud": ("", "", None),
}


@dataclass(frozen=True, slots=True)
class _Route:
    method: str
    pattern: re.Pattern[str]
    action: str
    kind: str | None = None
    # The path group with the target's id, or 0 when the request creates the target
    # (its id and name come from the response).
    target: int | None = None
    # The path group with the project, for targets created inside one.
    project: int | None = None


def _r(method: str, path: str, action: str, kind: str | None = None, target: int | None = None,
       project: int | None = None) -> _Route:  # fmt: skip
    return _Route(method, re.compile(f"^{path}$"), action, kind, target, project)


_ID = "([^/]+)"
_ROUTES: tuple[_Route, ...] = (
    _r("POST", "/api/auth/login", "sign in"),
    _r("POST", "/api/auth/logout", "sign out"),
    _r("POST", "/api/auth/password", "change own password"),
    _r("POST", "/api/projects", "create project", "project", 0),
    _r("PUT", "/api/projects/order", "reorder projects"),
    _r("PATCH", f"/api/projects/{_ID}", "update project", "project", 1),
    _r("DELETE", f"/api/projects/{_ID}", "delete project", "project", 1),
    _r("POST", f"/api/projects/{_ID}/lock", "take the lock of project", "project", 1),
    _r("DELETE", f"/api/projects/{_ID}/lock", "release the lock of project", "project", 1),
    _r("PUT", f"/api/projects/{_ID}/appearance", "recolour project", "project", 1),
    _r("POST", f"/api/projects/{_ID}/tiles", "upload tile", "tile", 0, 1),
    _r("DELETE", f"/api/projects/{_ID}/tiles/{_ID}", "delete tile", "tile", 2, 1),
    _r("POST", f"/api/projects/{_ID}/sites", "create site", "site", 0, 1),
    _r("POST", f"/api/projects/{_ID}/annotations", "create annotation", "annotation", 0, 1),
    _r("PATCH", f"/api/sites/{_ID}", "update site", "site", 1),
    _r("DELETE", f"/api/sites/{_ID}", "delete site", "site", 1),
    _r("POST", f"/api/sites/{_ID}/build", "build site", "site", 1),
    _r("POST", f"/api/sites/{_ID}/exports", "export site", "site", 1),
    _r("PATCH", f"/api/exports/{_ID}", "update export", "export", 1),
    _r("DELETE", f"/api/exports/{_ID}", "delete export", "export", 1),
    _r("PATCH", f"/api/annotations/{_ID}", "update annotation", "annotation", 1),
    _r("DELETE", f"/api/annotations/{_ID}", "delete annotation", "annotation", 1),
    _r("POST", "/api/admin/users", "create user", "user", 0),
    _r("PATCH", f"/api/admin/users/{_ID}", "update user", "user", 1),
    _r("DELETE", f"/api/admin/users/{_ID}", "delete user", "user", 1),
    _r("DELETE", f"/api/admin/users/{_ID}/sessions", "end the sessions of user", "user", 1),
    _r("POST", "/api/admin/impersonate", "start acting as"),
    _r("DELETE", "/api/admin/impersonate", "stop acting as"),
    _r("POST", "/api/upload", "upload point cloud", "point cloud", 0),
    _r("POST", f"/api/pointcloud/{_ID}/convert", "convert point cloud", "point cloud", 1),
    _r("POST", f"/api/pointcloud/{_ID}/crop", "crop point cloud", "point cloud", 1),
    _r("DELETE", f"/api/pointcloud/{_ID}", "delete point cloud", "point cloud", 1),
)

_VERBS = {"POST": "create", "PUT": "set", "PATCH": "update", "DELETE": "delete"}


def _route(method: str, path: str) -> tuple[_Route, re.Match[str]] | None:
    for route in _ROUTES:
        if route.method == method and (match := route.pattern.match(path)):
            return route, match
    return None


def _lookup(db: sqlite3.Connection, kind: str, target_id: str) -> dict[str, Any]:
    table, column, project_column = _TABLES.get(kind, ("", "", None))
    found: dict[str, Any] = {"type": kind, "id": target_id}
    if not table:
        return found
    row = db.execute(
        f"SELECT {column} AS name"
        + (f", {project_column} AS project" if project_column else "")
        + f" FROM {table} WHERE id = ?",
        (target_id,),
    ).fetchone()
    if row:
        found["name"] = row["name"]
        found["project"] = row["project"] if project_column else None
    return found


def _target(db: sqlite3.Connection, method: str, path: str) -> dict[str, Any]:
    """The target named before the change (a deleted one keeps its name in the log)."""
    found = _route(method, path)
    if found is None:
        return {}
    route, match = found
    target: dict[str, Any] = {"type": route.kind} if route.kind else {}
    if route.target:
        target = _lookup(db, route.kind or "", match.group(route.target))
    if route.project:
        target["project"] = match.group(route.project)
    return target


def _action(method: str, path: str, body: dict[str, Any] | None) -> str:
    found = _route(method, path)
    if found is None:
        parts = [p for p in path.split("/")[2:] if p]
        return f"{_VERBS.get(method, method.lower())} {parts[-1] if parts else ''}".strip()
    action = found[0].action
    if action == "update export" and body and "hidden" in body:
        return "hide export" if body["hidden"] else "show export"
    return action


def _small_json(request_body: bytes) -> dict[str, Any] | None:
    try:
        value = json.loads(request_body or b"null")
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def install_audit(app: FastAPI) -> None:
    @app.middleware("http")
    async def audit(request: Request, call_next):  # type: ignore[no-untyped-def]
        method = request.method
        path = request.url.path
        if (
            method not in _VERBS
            or not path.startswith("/api/")
            or any(p.match(path) for p in _SKIP)
        ):
            return await call_next(request)
        body: dict[str, Any] | None = None
        is_json = request.headers.get("content-type", "").startswith("application/json")
        if is_json and int(request.headers.get("content-length") or 0) <= 65536:
            body = _small_json(await request.body())
        # The log must never break the request it records.
        user = None
        target: dict[str, Any] = {}
        try:
            db = connect(app.state.db_path)
            try:
                token = request.cookies.get(auth.SESSION_COOKIE)
                user = auth.user_for_session(db, token, app.state.clock()) if token else None
                target = _target(db, method, path)
            finally:
                db.close()
        except Exception:  # noqa: BLE001
            logger.exception("Audit: could not read the target of %s %s", method, path)
        response: Response = await call_next(request)
        created = await _created(method, path, response)
        if created is not None:
            response, made = created
            target = {**target, **{k: v for k, v in made.items() if v is not None}}
        if target.get("type") == "project" and target.get("id"):
            target["project"] = target["id"]
        actor = (user.impersonator or user).username if user else None
        acting = user.username if user and user.impersonator else None
        if path == "/api/auth/login" and body:
            actor = str(body.get("username", ""))[:80] or None
        name = target.get("name")
        if not name and body:
            name = next(
                (str(body[key])[:200] for key in ("name", "title", "username") if body.get(key)),
                None,
            )
        if not name and request.headers.get("x-filename"):
            name = request.headers["x-filename"][:200]
        detail = None
        if body:
            # What changed, without secrets or large values.
            kept = {
                key: value
                for key, value in body.items()
                if "password" not in key and key != "head" and len(json.dumps(value)) <= 300
            }
            detail = json.dumps(kept) if kept else None
        try:
            db = connect(app.state.db_path)
        except Exception:  # noqa: BLE001
            logger.exception("Audit: no database for %s %s", method, path)
            return response
        try:
            db.execute(
                "INSERT INTO audit_log (at, actor, acting_as, action, target_type, target_id, "
                "target_name, project_id, status, detail) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    to_iso(app.state.clock()),
                    actor,
                    acting,
                    _action(method, path, body),
                    target.get("type"),
                    target.get("id"),
                    name,
                    target.get("project"),
                    response.status_code,
                    detail,
                ),
            )
            db.commit()
        except Exception:  # noqa: BLE001
            logger.exception("Audit: could not record %s %s", method, path)
        finally:
            db.close()
        return response


async def _created(
    method: str, path: str, response: Response
) -> tuple[Response, dict[str, Any]] | None:
    """For a request that creates its target: the id and name from the JSON answer (the
    response is rebuilt from the bytes read)."""
    found = _route(method, path)
    if (
        found is None
        or found[0].target != 0
        or not 200 <= response.status_code < 300
        or "json" not in response.headers.get("content-type", "")
    ):
        return None
    body = b"".join([chunk async for chunk in response.body_iterator])  # type: ignore[attr-defined]
    rebuilt = Response(
        content=body,
        status_code=response.status_code,
        headers=dict(response.headers),
        background=response.background,
    )
    value = _small_json(body)
    if value is None:
        return rebuilt, {}
    return rebuilt, {
        "id": value.get("id") if isinstance(value.get("id"), str) else None,
        "name": next(
            (
                str(value[k])[:200]
                for k in ("name", "title", "filename", "username")
                if value.get(k)
            ),
            None,
        ),
    }
