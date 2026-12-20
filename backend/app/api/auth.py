from __future__ import annotations

import sqlite3
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import current_user, get_clock
from app.core.clock import Clock
from app.core.errors import (
    ErrorResponse,
    ForbiddenError,
    InvalidCredentialsError,
    TooManyAttemptsError,
)
from app.db import get_db
from app.services import auth
from app.services.auth import SESSION_COOKIE, User

router = APIRouter(prefix="/api")


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str
    password: str


class ImpersonatorResponse(BaseModel):
    username: str


class UserResponse(BaseModel):
    id: str
    username: str
    role: str = Field(description="admin, editor or viewer")
    impersonator: ImpersonatorResponse | None = Field(
        default=None, description="The admin acting as this user, while they do"
    )

    @classmethod
    def from_user(cls, user: User) -> UserResponse:
        return cls(
            id=user.id,
            username=user.username,
            role=user.shown_role,
            impersonator=ImpersonatorResponse(username=user.impersonator.username)
            if user.impersonator
            else None,
        )


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current: str = Field(min_length=1, max_length=200)
    new: str = Field(min_length=1, max_length=200)


# Failed sign-ins per name and address: five in five minutes, then five minutes of 429.
_FAILURES_ALLOWED = 5
_FAILURE_WINDOW = timedelta(minutes=5)


class SessionResponse(BaseModel):
    user: UserResponse


class LimitsResponse(BaseModel):
    maxUploadBytes: int
    siteWarnPoints: int = Field(description="Above this estimate a build is slow: a warning")
    siteMaxPoints: int = Field(description="Above this estimate Build is refused")
    jobTimeoutSeconds: float = Field(description="Each processing step stops after this")
    jobWorkers: int = Field(description="Builds, exports and 3D views run this many at once")
    minFreeBytes: int = Field(description="Disk kept free: uploads and jobs are refused below")
    diskFreeBytes: int = Field(description="Free disk on the server now")


_LOGIN_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Unknown user or wrong password"},
    422: {"model": ErrorResponse, "description": "Invalid request"},
}
_SESSION_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "No valid session"},
}


@router.post("/auth/login", response_model=SessionResponse, responses=_LOGIN_ERRORS)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: sqlite3.Connection = Depends(get_db),
    clock: Clock = Depends(get_clock),
) -> SessionResponse:
    settings = request.app.state.settings
    now = clock()
    if not hasattr(request.app.state, "login_failures"):
        request.app.state.login_failures = {}
    failures = request.app.state.login_failures
    key = (body.username.lower(), request.client.host if request.client else "")
    if len(failures) > 200:
        # Forget names that stopped failing, so the table stays small.
        for stale in [k for k, times in failures.items() if now - times[-1] >= _FAILURE_WINDOW]:
            del failures[stale]
    recent = [at for at in failures.get(key, []) if now - at < _FAILURE_WINDOW]
    if len(recent) >= _FAILURES_ALLOWED:
        failures[key] = recent
        raise TooManyAttemptsError()
    user = auth.authenticate(db, body.username, body.password)
    if user is None:
        failures[key] = [*recent, now]
        raise InvalidCredentialsError()
    failures.pop(key, None)
    token = auth.create_session(db, user, clock(), settings.session_ttl_seconds)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return SessionResponse(user=UserResponse.from_user(user))


@router.post(
    "/auth/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses=_SESSION_ERRORS,
)
def logout(
    request: Request,
    _: User = Depends(current_user),
    db: sqlite3.Connection = Depends(get_db),
) -> Response:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        auth.end_session(db, token)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax")
    return response


@router.post(
    "/auth/password",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={**_SESSION_ERRORS, 403: {"model": ErrorResponse, "description": "Wrong password"}},
)
def change_password(
    body: PasswordChange,
    user: User = Depends(current_user),
    db: sqlite3.Connection = Depends(get_db),
) -> Response:
    """The signed-in person changes their own password (not while acting as someone)."""
    if user.impersonator is not None:
        raise ForbiddenError("Stop acting as another user to change a password")
    if not auth.verify_password(db, user.id, body.current):
        raise ForbiddenError("The current password is wrong")
    db.execute(
        "UPDATE users SET password_hash = ? WHERE id = ?", (auth.hash_password(body.new), user.id)
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/auth/me", response_model=SessionResponse, responses=_SESSION_ERRORS)
def me(user: User = Depends(current_user)) -> SessionResponse:
    return SessionResponse(user=UserResponse.from_user(user))


@router.get("/limits", response_model=LimitsResponse, responses=_SESSION_ERRORS)
def limits(request: Request, _: User = Depends(current_user)) -> LimitsResponse:
    settings = request.app.state.settings
    return LimitsResponse(
        maxUploadBytes=settings.max_upload_bytes,
        siteWarnPoints=settings.site_warn_points,
        siteMaxPoints=settings.site_max_points,
        jobTimeoutSeconds=settings.conversion_timeout_seconds,
        jobWorkers=settings.job_workers,
        minFreeBytes=settings.min_free_bytes,
        diskFreeBytes=request.app.state.storage.free_bytes(),
    )
