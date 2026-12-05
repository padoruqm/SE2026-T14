from __future__ import annotations

import sqlite3

from fastapi import Depends, Request
from fastapi.security import APIKeyCookie

from app.core.clock import Clock
from app.core.errors import ForbiddenError, UnauthenticatedError
from app.db import get_db
from app.services import auth
from app.services.auth import SESSION_COOKIE, User
from app.services.projects import check_lock_holder

_session_cookie = APIKeyCookie(name=SESSION_COOKIE, scheme_name="cookieAuth", auto_error=False)


def get_clock(request: Request) -> Clock:
    return request.app.state.clock


def current_user(
    request: Request,
    token: str | None = Depends(_session_cookie),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> User:
    """The signed-in user, or 401 UNAUTHENTICATED. With APP_AUTH_DISABLED every
    request is the editor `dev`."""
    if request.app.state.settings.auth_disabled:
        return auth.dev_user(db)
    user = auth.user_for_session(db, token, clock()) if token else None
    if user is None:
        raise UnauthenticatedError()
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    """The admin behind the request (also while acting as someone else), or 403."""
    real = user.impersonator or user
    if not real.is_admin:
        raise ForbiddenError()
    return real


def require_editor(user: User = Depends(current_user)) -> User:
    """`current_user` that must be an editor, or 403 FORBIDDEN. Use on every
    write route."""
    if user.role != "editor":
        raise ForbiddenError()
    return user


def ensure_project_lock(db: sqlite3.Connection, clock: Clock, user: User, project_id: str) -> None:
    """Raise unless `user` holds a live lock on the project (404 if it does not
    exist). For routes whose path has no `project_id`, such as `/sites/{id}`:
    load the row, then call this with its project."""
    check_lock_holder(db, project_id, user, clock())


def require_project_lock(
    project_id: str,
    user: User = Depends(require_editor),
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> User:
    """Dependency for every write route of a project (a path with
    `{project_id}`): the caller must be an editor (403 FORBIDDEN) who holds a
    live lease on the project. Otherwise 409 LOCKED, with `details.heldBy` set to
    the editor holding it, or null when nobody does (the lease expired or the
    project was never opened). 404 NOT_FOUND for an unknown project. Returns the
    user."""
    ensure_project_lock(db, clock, user, project_id)
    return user


__all__ = [
    "current_user",
    "ensure_project_lock",
    "get_clock",
    "get_db",
    "require_editor",
    "require_project_lock",
]
