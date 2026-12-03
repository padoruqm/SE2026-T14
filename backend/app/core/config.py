from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

Role = Literal["editor", "viewer"]
ROLES: tuple[str, ...] = ("editor", "viewer")


@dataclass(frozen=True, slots=True)
class SeedUser:
    username: str
    role: Role
    password: str


def parse_users(value: str) -> tuple[SeedUser, ...]:
    """Parse `name:role:password,name:role:password` (demo accounts only)."""
    users: list[SeedUser] = []
    for entry in value.split(","):
        entry = entry.strip()
        if not entry:
            continue
        parts = entry.split(":", 2)
        if len(parts) != 3 or not parts[0] or not parts[2]:
            raise ValueError("APP_USERS entries must look like name:role:password")
        username, role, password = parts
        if role not in ROLES:
            raise ValueError(f"APP_USERS role must be one of {ROLES}, got {role!r}")
        users.append(SeedUser(username, role, password))  # type: ignore[arg-type]
    return tuple(users)


@dataclass(frozen=True, slots=True)
class Settings:
    storage_root: Path
    max_upload_bytes: int
    potree_converter_path: str | None = None
    conversion_timeout_seconds: float = 600.0
    job_workers: int = 1
    # Direct construction (tests) runs without a login; `from_environment`
    # turns authentication on unless APP_AUTH_DISABLED=1.
    auth_disabled: bool = True
    users: tuple[SeedUser, ...] = ()
    session_ttl_seconds: int = 43200
    lock_ttl_seconds: int = 600
    db_path: Path | None = None

    @property
    def database_path(self) -> Path:
        return self.db_path or self.storage_root / "app.db"

    @classmethod
    def from_environment(cls) -> "Settings":
        storage_root = Path(os.getenv("APP_STORAGE_ROOT", "./data/runtime"))
        return cls(
            storage_root=storage_root,
            max_upload_bytes=int(os.getenv("APP_MAX_UPLOAD_BYTES", 100 * 1024 * 1024)),
            potree_converter_path=os.getenv("APP_POTREE_CONVERTER_PATH") or None,
            conversion_timeout_seconds=float(
                os.getenv("APP_JOB_TIMEOUT_SECONDS") or 600
            ),
            job_workers=int(os.getenv("APP_JOB_WORKERS") or 1),
            auth_disabled=os.getenv("APP_AUTH_DISABLED", "").strip() == "1",
            users=parse_users(os.getenv("APP_USERS", "")),
            session_ttl_seconds=int(os.getenv("APP_SESSION_TTL_SECONDS") or 43200),
            lock_ttl_seconds=int(os.getenv("APP_LOCK_TTL_SECONDS") or 600),
            db_path=Path(os.environ["APP_DB_PATH"]) if os.getenv("APP_DB_PATH") else None,
        )
