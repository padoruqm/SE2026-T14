"""Who is around: every signed-in page reports where it is every few seconds (`POST`), and the
people list (`GET`) says who is online, where, who holds which project's editing lock, and when
the others were last seen. Where each person is lives in memory; `last_seen_at` is stored."""

from __future__ import annotations

import sqlite3
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import current_user, get_clock
from app.core.clock import Clock, from_iso, to_iso
from app.db import get_db
from app.services.auth import User

router = APIRouter(prefix="/api")

# A page reports every 20 s; three missed reports and the person counts as gone.
ONLINE_FOR = timedelta(seconds=65)


class PresenceReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    view: Literal["map", "3d", "other"] = "other"
    projectId: str | None = Field(default=None, max_length=64)
    siteId: str | None = Field(default=None, max_length=64)


class Place(BaseModel):
    view: Literal["map", "3d", "other"]
    projectId: str | None
    projectName: str | None
    siteId: str | None
    siteName: str | None


class Editing(BaseModel):
    projectId: str
    projectName: str
    since: str


class Person(BaseModel):
    username: str
    role: Literal["admin", "editor", "viewer"]
    online: bool
    lastSeenAt: str | None
    place: Place | None = Field(description="Where the person is, while online")
    editing: Editing | None = Field(
        description="The project whose editing lock the person took last (see editingProjects)"
    )
    editingProjects: list[Editing] = Field(
        default_factory=list,
        description="Every project whose editing lock the person holds, the latest taken first",
    )


def _places(request: Request) -> dict[str, tuple[PresenceReport, str]]:
    if not hasattr(request.app.state, "presence"):
        request.app.state.presence = {}
    return request.app.state.presence  # type: ignore[no-any-return]


@router.post("/presence", status_code=204)
def report_presence(
    body: PresenceReport,
    request: Request,
    user: User = Depends(current_user),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> None:
    now = to_iso(clock())
    # An admin acting as someone is still the admin here: the acted account stays as it was.
    real = user.impersonator or user
    _places(request)[real.id] = (body, now)
    db.execute("UPDATE users SET last_seen_at = ? WHERE id = ?", (now, real.id))
    db.commit()


@router.get("/presence", response_model=list[Person])
def list_presence(
    request: Request,
    user: User = Depends(current_user),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> list[Person]:
    now = clock()
    places = _places(request)
    projects = {row["id"]: row["name"] for row in db.execute("SELECT id, name FROM projects")}
    sites = {row["id"]: row["name"] for row in db.execute("SELECT id, name FROM sites")}
    # A person can hold the locks of several projects (one per project, not per person).
    locks: dict[str, list[Editing]] = {}
    for lock in db.execute(
        "SELECT l.user_id, l.project_id, l.acquired_at, p.name FROM project_locks l "
        "JOIN projects p ON p.id = l.project_id WHERE l.expires_at > ? "
        "ORDER BY l.acquired_at DESC, p.name, l.project_id",
        (to_iso(now),),
    ):
        locks.setdefault(lock["user_id"], []).append(
            Editing(
                projectId=lock["project_id"], projectName=lock["name"], since=lock["acquired_at"]
            )
        )
    people: list[Person] = []
    for row in db.execute(
        "SELECT id, username, role, is_admin, last_seen_at FROM users WHERE password_hash != '!' "
        "ORDER BY username"
    ):
        seen = row["last_seen_at"]
        online = bool(seen) and now - from_iso(seen) < ONLINE_FOR
        reported = places.get(row["id"])
        place = None
        if online and reported:
            report = reported[0]
            place = Place(
                view=report.view,
                projectId=report.projectId if report.projectId in projects else None,
                projectName=projects.get(report.projectId or ""),
                siteId=report.siteId if report.siteId in sites else None,
                siteName=sites.get(report.siteId or ""),
            )
        editing = locks.get(row["id"], [])
        people.append(
            Person(
                username=row["username"],
                role="admin" if row["is_admin"] else row["role"],
                online=online,
                lastSeenAt=seen,
                place=place,
                editing=editing[0] if editing else None,
                editingProjects=editing,
            )
        )
    return people
