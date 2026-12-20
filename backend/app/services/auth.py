from __future__ import annotations

import hashlib
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import uuid4

from pwdlib import PasswordHash

from app.core.clock import from_iso, to_iso
from app.core.config import SeedUser
from app.db import transaction

SESSION_COOKIE = "pce_session"
DEV_USERNAME = "dev"

_hasher = PasswordHash.recommended()
# Verified when the username is unknown, so a miss costs as much as a wrong password.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))
# Stored for the `dev` user: not a valid hash, so no password ever matches.
_NO_PASSWORD = "!"


@dataclass(frozen=True, slots=True)
class User:
    id: str
    username: str
    # 'editor' or 'viewer': what the permission checks read. An admin is an editor too.
    role: str
    is_admin: bool = False
    # Set while an admin acts as this user: the admin.
    impersonator: User | None = None

    @property
    def shown_role(self) -> str:
        return "admin" if self.is_admin else self.role


def _user(row: sqlite3.Row) -> User:
    keys = row.keys()
    return User(
        id=row["id"],
        username=row["username"],
        role=row["role"],
        is_admin=bool(row["is_admin"]) if "is_admin" in keys else False,
    )


def _hash_token(token: str) -> str:
    # Tokens carry 256 random bits, so a plain SHA-256 is enough; only this
    # digest is stored.
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def seed_users(connection: sqlite3.Connection, users: tuple[SeedUser, ...], now: datetime) -> None:
    """Create the listed accounts that do not exist yet; existing ones are kept."""
    for seed in users:
        exists = connection.execute(
            "SELECT 1 FROM users WHERE username = ?", (seed.username,)
        ).fetchone()
        if exists:
            continue
        _insert_user(connection, seed.username, seed.role, _hasher.hash(seed.password), now)


def ensure_dev_user(connection: sqlite3.Connection, now: datetime) -> None:
    """The account every request acts as when authentication is disabled."""
    exists = connection.execute(
        "SELECT 1 FROM users WHERE username = ?", (DEV_USERNAME,)
    ).fetchone()
    if not exists:
        _insert_user(connection, DEV_USERNAME, "editor", _NO_PASSWORD, now)


def _insert_user(
    connection: sqlite3.Connection,
    username: str,
    role: str,
    password_hash: str,
    now: datetime,
) -> None:
    with transaction(connection):
        connection.execute(
            "INSERT OR IGNORE INTO users (id, username, password_hash, role, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (f"usr_{uuid4().hex}", username, password_hash, role, to_iso(now)),
        )


def dev_user(connection: sqlite3.Connection) -> User:
    row = connection.execute(
        "SELECT id, username, role FROM users WHERE username = ?", (DEV_USERNAME,)
    ).fetchone()
    return _user(row)


def authenticate(connection: sqlite3.Connection, username: str, password: str) -> User | None:
    row = connection.execute(
        "SELECT id, username, role, is_admin, disabled, password_hash FROM users "
        "WHERE username = ?",
        (username,),
    ).fetchone()
    if row is not None and row["disabled"]:
        _hasher.verify(password, _DUMMY_HASH)
        return None
    stored = row["password_hash"] if row else _DUMMY_HASH
    if stored == _NO_PASSWORD:
        stored = _DUMMY_HASH
        row = None
    matches = _hasher.verify(password, stored)
    return _user(row) if row and matches else None


def create_session(
    connection: sqlite3.Connection, user: User, now: datetime, ttl_seconds: int
) -> str:
    token = secrets.token_urlsafe(32)
    with transaction(connection):
        connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (to_iso(now),))
        # One session per account: signing in ends the sessions of other browsers.
        connection.execute("DELETE FROM sessions WHERE user_id = ?", (user.id,))
        connection.execute(
            "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) "
            "VALUES (?, ?, ?, ?)",
            (
                _hash_token(token),
                user.id,
                to_iso(now),
                to_iso(now + timedelta(seconds=ttl_seconds)),
            ),
        )
    return token


def user_for_session(connection: sqlite3.Connection, token: str, now: datetime) -> User | None:
    row = connection.execute(
        "SELECT u.id, u.username, u.role, u.is_admin, u.disabled, s.expires_at, s.acting_as "
        "FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
        (_hash_token(token),),
    ).fetchone()
    if row is None or from_iso(row["expires_at"]) <= now or row["disabled"]:
        return None
    user = _user(row)
    if row["acting_as"] and user.is_admin:
        target = connection.execute(
            "SELECT id, username, role, is_admin FROM users WHERE id = ? AND disabled = 0",
            (row["acting_as"],),
        ).fetchone()
        if target is not None:
            acted = _user(target)
            # The acted user's rights, never more (an admin acted as is treated as an editor).
            return User(acted.id, acted.username, acted.role, False, impersonator=user)
    return user


def set_acting_as(connection: sqlite3.Connection, token: str, user_id: str | None) -> None:
    """Start (a user id) or stop (None) acting as someone else in this session."""
    with transaction(connection):
        connection.execute(
            "UPDATE sessions SET acting_as = ? WHERE token_hash = ?",
            (user_id, _hash_token(token)),
        )


def ensure_admin(connection: sqlite3.Connection, password: str, now: datetime) -> None:
    """The first start makes an account `admin`; nothing happens once an admin exists."""
    if connection.execute("SELECT 1 FROM users WHERE is_admin = 1").fetchone():
        return
    existing = connection.execute("SELECT id FROM users WHERE username = 'admin'").fetchone()
    with transaction(connection):
        if existing:
            connection.execute(
                "UPDATE users SET is_admin = 1, role = 'editor', disabled = 0 WHERE id = ?",
                (existing["id"],),
            )
        else:
            connection.execute(
                "INSERT INTO users (id, username, password_hash, role, created_at, is_admin) "
                "VALUES (?, 'admin', ?, 'editor', ?, 1)",
                (f"usr_{uuid4().hex}", _hasher.hash(password), to_iso(now)),
            )


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(connection: sqlite3.Connection, user_id: str, password: str) -> bool:
    row = connection.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
    return bool(row) and _hasher.verify(password, row["password_hash"])


def end_session(connection: sqlite3.Connection, token: str) -> None:
    connection.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash_token(token),))
