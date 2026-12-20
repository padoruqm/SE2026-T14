from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.storage.objects import ObjectStore, S3ObjectStore, S3Settings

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
    site_warn_points: int = 50_000_000
    site_max_points: int = 150_000_000
    # Direct construction (tests) runs without a login; `from_environment`
    # turns authentication on unless APP_AUTH_DISABLED=1.
    auth_disabled: bool = True
    users: tuple[SeedUser, ...] = ()
    session_ttl_seconds: int = 43200
    lock_ttl_seconds: int = 600
    db_path: Path | None = None
    # The password of the first admin account, made on the first start (tailnet use only).
    admin_password: str = "admin"
    storage: str = "local"
    s3_endpoint: str | None = None
    s3_bucket: str = "pce"
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    s3_region: str = "us-east-1"
    cache_max_bytes: int | None = None
    min_free_bytes: int = 0

    @property
    def database_path(self) -> Path:
        return self.db_path or self.storage_root / "app.db"

    @classmethod
    def from_environment(cls) -> Settings:
        storage_root = Path(os.getenv("APP_STORAGE_ROOT", "./data/runtime"))
        return cls(
            storage_root=storage_root,
            max_upload_bytes=int(os.getenv("APP_MAX_UPLOAD_BYTES", 512 * 1024 * 1024)),
            potree_converter_path=os.getenv("APP_POTREE_CONVERTER_PATH") or None,
            conversion_timeout_seconds=float(os.getenv("APP_JOB_TIMEOUT_SECONDS") or 600),
            job_workers=int(os.getenv("APP_JOB_WORKERS") or 1),
            site_warn_points=int(os.getenv("APP_SITE_WARN_POINTS") or 50_000_000),
            site_max_points=int(os.getenv("APP_SITE_MAX_POINTS") or 150_000_000),
            auth_disabled=os.getenv("APP_AUTH_DISABLED", "").strip() == "1",
            users=parse_users(os.getenv("APP_USERS", "")),
            session_ttl_seconds=int(os.getenv("APP_SESSION_TTL_SECONDS") or 43200),
            lock_ttl_seconds=int(os.getenv("APP_LOCK_TTL_SECONDS") or 600),
            db_path=Path(os.environ["APP_DB_PATH"]) if os.getenv("APP_DB_PATH") else None,
            admin_password=os.getenv("APP_ADMIN_PASSWORD") or "admin",
            storage=(os.getenv("APP_STORAGE") or "local").strip().lower(),
            s3_endpoint=os.getenv("APP_S3_ENDPOINT") or None,
            s3_bucket=os.getenv("APP_S3_BUCKET") or "pce",
            s3_access_key=os.getenv("APP_S3_ACCESS_KEY") or None,
            s3_secret_key=os.getenv("APP_S3_SECRET_KEY") or None,
            s3_region=os.getenv("APP_S3_REGION") or "us-east-1",
            cache_max_bytes=(
                int(float(os.environ["APP_CACHE_MAX_GB"]) * 1024**3)
                if os.getenv("APP_CACHE_MAX_GB")
                else None
            ),
            min_free_bytes=int(float(os.getenv("APP_MIN_FREE_GB") or 5) * 1024**3),
        )

    def object_store(self) -> ObjectStore | None:
        """Create an object store when configured, or use local storage."""
        if self.storage == "local":
            return None
        if self.storage != "s3":
            raise ValueError(f"APP_STORAGE must be local or s3, got {self.storage!r}")
        if not (self.s3_endpoint and self.s3_access_key and self.s3_secret_key):
            raise ValueError(
                "APP_STORAGE=s3 needs APP_S3_ENDPOINT, APP_S3_ACCESS_KEY and APP_S3_SECRET_KEY"
            )
        return S3ObjectStore(
            S3Settings(
                endpoint=self.s3_endpoint,
                bucket=self.s3_bucket,
                access_key=self.s3_access_key,
                secret_key=self.s3_secret_key,
                region=self.s3_region,
            )
        )
