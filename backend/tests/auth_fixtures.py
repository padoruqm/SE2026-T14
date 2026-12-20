from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings, parse_users
from app.main import create_app

USERS = "alice:editor:alice-pw,bob:editor:bob-pw,vera:viewer:vera-pw"


class FakeClock:
    """A settable clock for lease and session expiry tests."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 2, 10, 0, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def secured_settings(root: Path, **overrides) -> Settings:
    values = dict(
        storage_root=root,
        max_upload_bytes=1024 * 1024,
        auth_disabled=False,
        users=parse_users(USERS),
    )
    values.update(overrides)
    return Settings(**values)


def password_of(username: str) -> str:
    return f"{username}-pw"


def anonymous(case: unittest.TestCase, app) -> TestClient:
    """A client with its own cookie jar. Entering the context keeps one event
    loop for all its requests instead of opening sockets for every call."""
    client = TestClient(app)
    client.__enter__()
    case.addCleanup(client.__exit__, None, None, None)
    return client


def signed_in(case: unittest.TestCase, app, username: str) -> TestClient:
    client = anonymous(case, app)
    response = client.post(
        "/api/auth/login", json={"username": username, "password": password_of(username)}
    )
    assert response.status_code == 200, response.text
    return client


def build_secured_app(root: Path, clock: FakeClock | None = None, **overrides):
    return create_app(secured_settings(root, **overrides), clock=clock)
