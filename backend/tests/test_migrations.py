from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.db import connect, migrate, run_migrations, transaction


class MigrationsTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.root = Path(temporary_directory.name)
        self.migrations = self.root / "migrations"
        self.migrations.mkdir()
        self.db_path = self.root / "test.db"

    def _write(self, name: str, sql: str) -> None:
        (self.migrations / name).write_text(sql, encoding="utf-8")

    def test_the_foundation_migration_creates_the_spec_tables(self) -> None:
        self.assertEqual([1, 2, 3, 4, 5, 6, 7, 8, 9], migrate(self.db_path))

        db = connect(self.db_path)
        self.addCleanup(db.close)
        columns = {
            table: [r["name"] for r in db.execute(f"PRAGMA table_info({table})")]
            for table in ("users", "sessions", "projects", "project_locks", "tiles", "sites")
        }
        self.assertEqual(
            ["id", "username", "password_hash", "role", "created_at", "last_seen_at"],
            columns["users"],
        )
        self.assertEqual(["token_hash", "user_id", "created_at", "expires_at"], columns["sessions"])
        self.assertEqual(
            [
                "id",
                "name",
                "crs",
                "status",
                "created_by",
                "created_at",
                "updated_at",
                "color",
                "sort_order",
                "note",
            ],
            columns["projects"],
        )
        self.assertEqual(
            ["project_id", "user_id", "acquired_at", "heartbeat_at", "expires_at"],
            columns["project_locks"],
        )
        self.assertEqual(
            [
                "id",
                "project_id",
                "filename",
                "size_bytes",
                "point_count",
                "min_x",
                "min_y",
                "min_z",
                "max_x",
                "max_y",
                "max_z",
                "crs",
                "footprint_wgs84",
                "stored_path",
                "crs_matches_project",
                "overlaps",
                "survey_key",
                "layer_id",
                "layer_label",
                "created_at",
            ],
            columns["tiles"],
        )
        self.assertEqual(
            [
                "id",
                "project_id",
                "layer_id",
                "name",
                "crs",
                "polygon_wgs84",
                "polygon_crs",
                "recipe",
                "dataset_id",
                "status",
                "error",
                "point_count",
                "bounds",
                "tile_ids",
                "created_by",
                "created_at",
                "updated_at",
                "note",
            ],
            columns["sites"],
        )

    def test_the_annotations_migrations_create_their_table(self) -> None:
        migrate(self.db_path)
        db = connect(self.db_path)
        self.addCleanup(db.close)

        columns = [r["name"] for r in db.execute("PRAGMA table_info(annotations)")]

        self.assertEqual(
            [
                "id",
                "project_id",
                "site_id",
                "x",
                "y",
                "z",
                "crs",
                "lon",
                "lat",
                "title",
                "note",
                "attributes",
                "created_by",
                "created_at",
                "updated_at",
                "kind",
                "geometry",
                "geometry_wgs84",
                "measurements",
            ],
            columns,
        )

    def test_exports_are_independent_snapshots_with_current_metadata_only(self) -> None:
        migrate(self.db_path)
        db = connect(self.db_path)
        self.addCleanup(db.close)

        columns = [row["name"] for row in db.execute("PRAGMA table_info(exports)")]
        self.assertEqual(
            [
                "id",
                "project_id",
                "project_name",
                "site_id",
                "site_name",
                "filename",
                "format",
                "size_bytes",
                "point_count",
                "bounds",
                "crs",
                "classes_kept",
                "recipe_snapshot",
                "note",
                "hidden",
                "created_by",
                "created_at",
                "polygon_wgs84",
                "polygon_crs",
                "layer_id",
                "layer_label",
                "extent_source",
            ],
            columns,
        )
        self.assertEqual(
            [("created_by", "users", "id")],
            [
                (row["from"], row["table"], row["to"])
                for row in db.execute("PRAGMA foreign_key_list(exports)")
            ],
        )
        self.assertEqual(
            "0",
            next(
                row["dflt_value"]
                for row in db.execute("PRAGMA table_info(exports)")
                if row["name"] == "hidden"
            ),
        )

    def test_the_schema_enforces_roles_statuses_and_foreign_keys(self) -> None:
        migrate(self.db_path)
        db = connect(self.db_path)
        self.addCleanup(db.close)

        with self.assertRaises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO users (id, username, password_hash, role, created_at) VALUES ('u', 'x', 'h', 'admin', 't')"
            )
        db.execute(
            "INSERT INTO users (id, username, password_hash, role, created_at) VALUES ('u', 'x', 'h', 'editor', 't')"
        )
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO projects (id, name, crs, status, created_by, created_at, updated_at) VALUES ('p', 'n', NULL, 'gone', 'u', 't', 't')"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO projects (id, name, crs, status, created_by, created_at, updated_at) VALUES ('p', 'n', NULL, 'draft', 'nobody', 't', 't')"
            )

    def test_running_again_applies_nothing(self) -> None:
        migrate(self.db_path)

        self.assertEqual([], migrate(self.db_path))

        db = connect(self.db_path)
        self.addCleanup(db.close)
        rows = db.execute("SELECT version, name FROM schema_migrations").fetchall()
        self.assertEqual(
            [
                (1, "foundation"),
                (2, "tiles"),
                (3, "sites"),
                (4, "exports"),
                (5, "annotations"),
                (6, "annotation_geometry"),
                (7, "export_extent"),
                (8, "project_appearance"),
                (9, "notes_presence"),
            ],
            [tuple(r) for r in rows],
        )

    def test_files_are_applied_in_numeric_order_and_each_only_once(self) -> None:
        self._write("0002_second.sql", "INSERT INTO log VALUES ('second');")
        self._write(
            "0001_first.sql", "CREATE TABLE log (entry TEXT); INSERT INTO log VALUES ('first');"
        )
        self._write("0010_tenth.sql", "INSERT INTO log VALUES ('tenth');")

        self.assertEqual([1, 2, 10], migrate(self.db_path, self.migrations))
        self.assertEqual([], migrate(self.db_path, self.migrations))

        db = connect(self.db_path)
        self.addCleanup(db.close)
        self.assertEqual(
            ["first", "second", "tenth"], [r[0] for r in db.execute("SELECT entry FROM log")]
        )

    def test_a_later_slice_can_add_a_file_after_earlier_ones_ran(self) -> None:
        self._write("0001_first.sql", "CREATE TABLE a (x INTEGER);")
        migrate(self.db_path, self.migrations)
        self._write("0002_more.sql", "CREATE TABLE b (y INTEGER);")

        self.assertEqual([2], migrate(self.db_path, self.migrations))

    def test_a_failing_migration_is_rolled_back_and_not_recorded(self) -> None:
        self._write("0001_ok.sql", "CREATE TABLE ok (x INTEGER);")
        self._write(
            "0002_bad.sql", "CREATE TABLE half (x INTEGER); INSERT INTO missing VALUES (1);"
        )

        with self.assertRaises(sqlite3.OperationalError):
            migrate(self.db_path, self.migrations)

        db = connect(self.db_path)
        self.addCleanup(db.close)
        self.assertEqual([1], [r[0] for r in db.execute("SELECT version FROM schema_migrations")])
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertIn("ok", tables)
        self.assertNotIn("half", tables)

    def test_bad_names_and_duplicate_numbers_are_rejected(self) -> None:
        self._write("first.sql", "SELECT 1;")
        with self.assertRaises(ValueError):
            migrate(self.db_path, self.migrations)

        (self.migrations / "first.sql").unlink()
        self._write("0001_a.sql", "SELECT 1;")
        self._write("0001_b.sql", "SELECT 1;")
        with self.assertRaises(ValueError):
            migrate(self.db_path, self.migrations)

    def test_the_connection_uses_wal_rows_and_foreign_keys(self) -> None:
        db = connect(self.db_path)
        self.addCleanup(db.close)

        self.assertEqual("wal", db.execute("PRAGMA journal_mode").fetchone()[0])
        self.assertEqual(1, db.execute("PRAGMA foreign_keys").fetchone()[0])
        self.assertEqual(1, db.execute("SELECT 1 AS one").fetchone()["one"])

    def test_a_transaction_rolls_back_on_error(self) -> None:
        db = connect(self.db_path)
        self.addCleanup(db.close)
        run_migrations(db)

        with self.assertRaises(RuntimeError):
            with transaction(db):
                db.execute(
                    "INSERT INTO users (id, username, password_hash, role, created_at) VALUES ('u', 'x', 'h', 'editor', 't')"
                )
                raise RuntimeError("boom")

        self.assertEqual(0, db.execute("SELECT COUNT(*) FROM users").fetchone()[0])
