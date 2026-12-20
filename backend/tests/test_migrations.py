from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.db import connect, migrate, run_migrations, transaction
from app.db.migrations import MIGRATIONS_DIR

# Every shipped migration, so a later slice's file does not break these tests.
ALL_VERSIONS = sorted(int(path.name[:4]) for path in MIGRATIONS_DIR.glob("*.sql"))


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
        self.assertEqual(ALL_VERSIONS, migrate(self.db_path))

        db = connect(self.db_path)
        self.addCleanup(db.close)
        columns = {
            table: [r["name"] for r in db.execute(f"PRAGMA table_info({table})")]
            for table in ("users", "sessions", "projects", "project_locks")
        }
        self.assertEqual(
            ["id", "username", "password_hash", "role", "created_at"], columns["users"][:5]
        )
        # Later migrations: presence (0009) and administration (0010).
        self.assertEqual(["last_seen_at", "is_admin", "disabled"], columns["users"][5:])
        self.assertEqual(
            ["token_hash", "user_id", "created_at", "expires_at"], columns["sessions"][:4]
        )
        self.assertEqual(
            ["id", "name", "crs", "status", "created_by", "created_at", "updated_at"],
            columns["projects"][:7],
        )
        self.assertEqual(
            ["project_id", "user_id", "acquired_at", "heartbeat_at", "expires_at"],
            columns["project_locks"],
        )

    def test_the_tiles_migration_creates_the_tiles_table(self) -> None:
        migrate(self.db_path)
        db = connect(self.db_path)
        self.addCleanup(db.close)

        columns = [r["name"] for r in db.execute("PRAGMA table_info(tiles)")]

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
            columns,
        )

    def test_the_sites_exports_and_annotations_migrations_create_their_tables(self) -> None:
        migrate(self.db_path)
        db = connect(self.db_path)
        self.addCleanup(db.close)

        columns = {
            table: [r["name"] for r in db.execute(f"PRAGMA table_info({table})")]
            for table in ("sites", "exports", "annotations")
        }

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
            columns["exports"],
        )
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
            columns["annotations"],
        )

    def test_the_export_extent_migration_backfills_from_sites_that_still_exist(self) -> None:
        import shutil

        for path in MIGRATIONS_DIR.glob("*.sql"):
            if int(path.name[:4]) < 7:
                shutil.copy(path, self.migrations / path.name)
        migrate(self.db_path, self.migrations)
        db = connect(self.db_path)
        self.addCleanup(db.close)
        polygon_wgs84 = "[[150.1, -34.1], [150.2, -34.1], [150.2, -34.0], [150.1, -34.1]]"
        polygon_crs = "[[300000.0, 6160000.0], [301000.0, 6160000.0], [301000.0, 6161000.0], [300000.0, 6160000.0]]"
        with transaction(db):
            db.execute(
                "INSERT INTO users (id, username, password_hash, role, created_at) VALUES ('u', 'erin', 'h', 'editor', 't')"
            )
            db.execute(
                "INSERT INTO projects (id, name, crs, status, created_by, created_at, updated_at) VALUES ('p', 'P', 'EPSG:28356', 'draft', 'u', 't', 't')"
            )
            for tile_id, layer_id, label, created in (
                ("t_old", "layer_old", "Old survey", "2026-01-01"),
                ("t_a", "layer_a", "Kiama2011", "2026-01-02"),
            ):
                db.execute(
                    "INSERT INTO tiles (id, project_id, filename, size_bytes, point_count, "
                    "min_x, min_y, min_z, max_x, max_y, max_z, crs, footprint_wgs84, "
                    "stored_path, crs_matches_project, overlaps, survey_key, layer_id, "
                    "layer_label, created_at) VALUES (?, 'p', ?, 1, 1, 0, 0, 0, 1, 1, 1, "
                    "'EPSG:28356', '[]', 'x', 1, '[]', 'k', ?, ?, ?)",
                    (tile_id, f"{tile_id}.las", layer_id, label, created),
                )
            # s1's layer still has tiles; s2's layer id is stale (derived again
            # since), so its label comes from the tiles it was built from.
            for site_id, layer_id, tile_ids in (
                ("s1", "layer_a", "[]"),
                ("s2", "layer_gone", '["t_old"]'),
            ):
                db.execute(
                    "INSERT INTO sites (id, project_id, layer_id, name, crs, polygon_wgs84, "
                    "polygon_crs, recipe, status, tile_ids, created_by, created_at, updated_at) "
                    "VALUES (?, 'p', ?, ?, 'EPSG:28356', ?, ?, '{}', 'ready', ?, 'u', 't', 't')",
                    (site_id, layer_id, site_id, polygon_wgs84, polygon_crs, tile_ids),
                )
            for export_id, site_id in (("e1", "s1"), ("e2", "s2"), ("e3", "s_deleted")):
                db.execute(
                    "INSERT INTO exports (id, project_id, project_name, site_id, site_name, "
                    "filename, format, size_bytes, point_count, bounds, crs, classes_kept, "
                    "recipe_snapshot, note, hidden, created_by, created_at) VALUES "
                    "(?, 'p', 'P', ?, 'S', 'f.laz', 'laz', 1, 1, '{}', NULL, NULL, '{}', "
                    "NULL, 0, 'u', 't')",
                    (export_id, site_id),
                )
        for path in MIGRATIONS_DIR.glob("*.sql"):
            shutil.copy(path, self.migrations / path.name)

        self.assertIn(7, migrate(self.db_path, self.migrations))

        rows = {
            row["id"]: tuple(row)[1:]
            for row in db.execute(
                "SELECT id, polygon_wgs84, polygon_crs, layer_id, layer_label, extent_source "
                "FROM exports ORDER BY id"
            )
        }
        self.assertEqual(
            {
                "e1": (polygon_wgs84, polygon_crs, "layer_a", "Kiama2011", "site"),
                "e2": (polygon_wgs84, polygon_crs, "layer_gone", "Old survey", "site"),
                "e3": (None, None, None, None, None),
            },
            rows,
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
            [(1, "foundation"), (2, "tiles"), (3, "sites"), (4, "exports"), (5, "annotations")],
            [tuple(r) for r in rows][:5],
        )
        self.assertEqual(ALL_VERSIONS, [r[0] for r in rows])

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
