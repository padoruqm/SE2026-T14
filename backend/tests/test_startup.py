from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.core.config import Settings, parse_users
from app.db import connect
from app.db.migrations import MIGRATIONS_DIR
from app.main import create_app


class StartupTest(unittest.TestCase):
    def test_creating_the_app_twice_on_one_file_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            settings = Settings(storage_root=Path(root), max_upload_bytes=1024)

            create_app(settings)
            create_app(settings)

            db = connect(Path(root) / "app.db")
            try:
                versions = [r[0] for r in db.execute("SELECT version FROM schema_migrations")]
            finally:
                db.close()
            shipped = sorted(int(p.name[:4]) for p in MIGRATIONS_DIR.glob("*.sql"))
            self.assertEqual(shipped, versions)

    def test_the_database_path_defaults_under_the_storage_root(self) -> None:
        settings = Settings(storage_root=Path("data"), max_upload_bytes=1)

        self.assertEqual(Path("data") / "app.db", settings.database_path)

    def test_the_database_path_can_be_set_explicitly(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            custom = Path(root) / "elsewhere" / "custom.db"
            settings = Settings(
                storage_root=Path(root) / "storage", max_upload_bytes=1, db_path=custom
            )

            create_app(settings)

            self.assertTrue(custom.exists())
            self.assertFalse((Path(root) / "storage" / "app.db").exists())


class SettingsTest(unittest.TestCase):
    def test_from_environment_defaults_to_the_tile_upload_limit(self) -> None:
        import os
        from unittest import mock

        with mock.patch.dict(os.environ, {"APP_STORAGE_ROOT": "x"}, clear=True):
            settings = Settings.from_environment()
        self.assertEqual(512 * 1024 * 1024, settings.max_upload_bytes)

    def test_users_are_parsed_from_the_environment_format(self) -> None:
        users = parse_users("ed:editor:pw1, vi:viewer:p:w2 ,")

        self.assertEqual(
            [("ed", "editor", "pw1"), ("vi", "viewer", "p:w2")],
            [(u.username, u.role, u.password) for u in users],
        )

    def test_bad_user_entries_are_rejected(self) -> None:
        for value in ("ed:editor", "ed:boss:pw", ":editor:pw", "ed:editor:"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    parse_users(value)

    def test_from_environment_enables_auth_unless_disabled(self) -> None:
        import os
        from unittest import mock

        base = {"APP_STORAGE_ROOT": "x", "APP_USERS": "ed:editor:pw"}
        with mock.patch.dict(os.environ, base, clear=True):
            settings = Settings.from_environment()
        self.assertFalse(settings.auth_disabled)
        self.assertEqual(43200, settings.session_ttl_seconds)
        self.assertEqual(600, settings.lock_ttl_seconds)
        self.assertEqual(("ed",), tuple(u.username for u in settings.users))

        with mock.patch.dict(
            os.environ,
            {
                **base,
                "APP_AUTH_DISABLED": "1",
                "APP_SESSION_TTL_SECONDS": "5",
                "APP_LOCK_TTL_SECONDS": "7",
                "APP_DB_PATH": "y.db",
            },
            clear=True,
        ):
            settings = Settings.from_environment()
        self.assertTrue(settings.auth_disabled)
        self.assertEqual(
            (5, 7, Path("y.db")),
            (settings.session_ttl_seconds, settings.lock_ttl_seconds, settings.database_path),
        )

    def test_from_environment_reads_object_storage_settings(self) -> None:
        import os
        from unittest import mock

        with mock.patch.dict(
            os.environ,
            {
                "APP_STORAGE": "s3",
                "APP_S3_ENDPOINT": "http://localhost:9000",
                "APP_S3_BUCKET": "pce-test",
                "APP_S3_ACCESS_KEY": "user",
                "APP_S3_SECRET_KEY": "secret",
                "APP_CACHE_MAX_GB": "1.5",
                "APP_MIN_FREE_GB": "2",
            },
            clear=True,
        ):
            settings = Settings.from_environment()

        self.assertEqual("s3", settings.storage)
        self.assertEqual("pce-test", settings.s3_bucket)
        self.assertEqual(int(1.5 * 1024**3), settings.cache_max_bytes)
        self.assertEqual(2 * 1024**3, settings.min_free_bytes)

    def test_object_store_requires_s3_connection_settings(self) -> None:
        settings = Settings(
            storage_root=Path("data"),
            max_upload_bytes=1,
            storage="s3",
        )

        with self.assertRaisesRegex(ValueError, "APP_S3_ENDPOINT"):
            settings.object_store()
