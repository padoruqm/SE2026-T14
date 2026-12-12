from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from auth_fixtures import FakeClock, build_secured_app, signed_in

from app.db import connect


class ProjectsApiTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.root = Path(temporary_directory.name)
        self.clock = FakeClock()
        self.app = build_secured_app(self.root, self.clock)
        self.alice = signed_in(self, self.app, "alice")
        self.viewer = signed_in(self, self.app, "vera")

    def _create(self, name: str = "Survey") -> dict:
        response = self.alice.post("/api/projects", json={"name": name})
        self.assertEqual(201, response.status_code, response.text)
        return response.json()

    def _lock(self, project_id: str) -> None:
        self.assertEqual(200, self.alice.post(f"/api/projects/{project_id}/lock").status_code)

    def test_create_returns_the_documented_shape(self) -> None:
        project = self._create("  North block  ")

        self.assertEqual(
            {
                "id",
                "name",
                "crs",
                "status",
                "tileCount",
                "siteCount",
                "createdAt",
                "updatedAt",
                "createdBy",
                "lock",
                "layers",
                "defaultLayerId",
                "stats",
                "thumbnail",
                "color",
                "sortOrder",
                "note",
            },
            set(project),
        )
        self.assertTrue(project["id"].startswith("prj_"))
        self.assertEqual("North block", project["name"])
        self.assertEqual(
            (None, "draft", 0, 0, "alice", None),
            (
                project["crs"],
                project["status"],
                project["tileCount"],
                project["siteCount"],
                project["createdBy"],
                project["lock"],
            ),
        )
        self.assertEqual("2026-12-02T10:00:00.000Z", project["updatedAt"])
        self.assertEqual(([], None), (project["layers"], project["defaultLayerId"]))
        self.assertEqual("2026-12-02T10:00:00.000Z", project["createdAt"])
        self.assertEqual(
            {
                "pointCount": 0,
                "areaKm2": 0.0,
                "siteStatusCounts": {
                    "empty": 0,
                    "building": 0,
                    "ready": 0,
                    "stale": 0,
                    "failed": 0,
                },
                "exportCount": 0,
                "latestExportAt": None,
                "annotationCount": 0,
                "lastActivityAt": "2026-12-02T10:00:00.000Z",
            },
            project["stats"],
        )
        self.assertEqual({"bounds": None, "tiles": [], "sites": []}, project["thumbnail"])

    def test_create_rejects_an_empty_or_unknown_field(self) -> None:
        for body in ({"name": "  "}, {}, {"name": "x", "crs": "EPSG:1"}):
            with self.subTest(body=body):
                response = self.alice.post("/api/projects", json=body)

                self.assertEqual(422, response.status_code)
                self.assertEqual("VALIDATION_ERROR", response.json()["error"]["code"])

    def test_list_is_in_creation_order_until_reordered_and_open_to_viewers(self) -> None:
        first = self._create("First")
        self.clock.advance(5)
        second = self._create("Second")

        listed = self.viewer.get("/api/projects")

        self.assertEqual(200, listed.status_code)
        self.assertEqual([first["id"], second["id"]], [p["id"] for p in listed.json()])

    def test_get_returns_the_project_or_404(self) -> None:
        project = self._create()

        self.assertEqual(project, self.viewer.get(f"/api/projects/{project['id']}").json())
        missing = self.viewer.get("/api/projects/prj_missing")
        self.assertEqual(404, missing.status_code)
        self.assertEqual("NOT_FOUND", missing.json()["error"]["code"])

    def test_patch_renames_and_changes_the_status_under_the_lock(self) -> None:
        project = self._create()
        self._lock(project["id"])
        self.clock.advance(10)

        response = self.alice.patch(
            f"/api/projects/{project['id']}", json={"name": "Renamed", "status": "active"}
        )

        self.assertEqual(200, response.status_code)
        body = response.json()
        self.assertEqual(("Renamed", "active"), (body["name"], body["status"]))
        self.assertEqual("2026-12-02T10:00:10.000Z", body["updatedAt"])
        self.assertEqual("alice", body["lock"]["heldBy"])

    def test_patch_with_only_a_status_keeps_the_name(self) -> None:
        project = self._create("Keep")
        self._lock(project["id"])

        response = self.alice.patch(f"/api/projects/{project['id']}", json={"status": "paused"})

        self.assertEqual(("Keep", "paused"), (response.json()["name"], response.json()["status"]))

    def test_patch_rejects_a_bad_status_and_unknown_fields(self) -> None:
        project = self._create()
        self._lock(project["id"])

        for body in ({"status": "archived"}, {"name": ""}, {"crs": "EPSG:4326"}):
            with self.subTest(body=body):
                response = self.alice.patch(f"/api/projects/{project['id']}", json=body)

                self.assertEqual(422, response.status_code)

    def test_patch_and_delete_need_the_lock(self) -> None:
        project = self._create()

        patched = self.alice.patch(f"/api/projects/{project['id']}", json={"name": "X"})
        deleted = self.alice.delete(f"/api/projects/{project['id']}")

        for response in (patched, deleted):
            self.assertEqual(409, response.status_code)
            self.assertEqual("LOCKED", response.json()["error"]["code"])
        self.assertEqual("Survey", self.alice.get(f"/api/projects/{project['id']}").json()["name"])

    def test_patch_and_delete_of_an_unknown_project_are_404(self) -> None:
        self.assertEqual(
            404, self.alice.patch("/api/projects/prj_x", json={"name": "A"}).status_code
        )
        self.assertEqual(404, self.alice.delete("/api/projects/prj_x").status_code)

    def test_delete_removes_the_project_its_lock_and_its_files(self) -> None:
        project = self._create()
        self._lock(project["id"])
        tiles = self.root / "projects" / project["id"] / "tiles"
        tiles.mkdir(parents=True)
        (tiles / "tile_1.las").write_bytes(b"x")

        response = self.alice.delete(f"/api/projects/{project['id']}")

        self.assertEqual(204, response.status_code)
        self.assertEqual(404, self.alice.get(f"/api/projects/{project['id']}").status_code)
        self.assertEqual([], self.alice.get("/api/projects").json())
        self.assertFalse((self.root / "projects" / project["id"]).exists())
        db = connect(self.root / "app.db")
        self.addCleanup(db.close)
        self.assertEqual(0, db.execute("SELECT COUNT(*) FROM project_locks").fetchone()[0])

    def test_projects_survive_recreating_the_app(self) -> None:
        project = self._create("Durable")
        self._lock(project["id"])

        restarted = signed_in(self, build_secured_app(self.root, self.clock), "bob")
        listed = restarted.get("/api/projects").json()

        self.assertEqual(["Durable"], [p["name"] for p in listed])
        self.assertEqual("alice", listed[0]["lock"]["heldBy"])
        refused = restarted.post(f"/api/projects/{project['id']}/lock")
        self.assertEqual(409, refused.status_code)

    def test_counts_come_from_the_tile_and_site_tables(self) -> None:
        project = self._create()
        db = connect(self.root / "app.db")
        self.addCleanup(db.close)
        db.execute(
            "INSERT INTO tiles (id, project_id, filename, size_bytes, point_count, "
            "min_x, min_y, min_z, max_x, max_y, max_z, crs, footprint_wgs84, stored_path, "
            "crs_matches_project, overlaps, survey_key, layer_id, layer_label, created_at) "
            "VALUES ('t1', ?, 'one.las', 100, 10, 174, -37, 0, 175, -36, 1, 'EPSG:4326', "
            "'[[174,-37],[175,-37],[175,-36],[174,-36],[174,-37]]', 'x', 1, '[]', 'k', "
            "'layer_t1', 'k', '2026-12-02T10:00:00Z'), "
            "('t2', ?, 'two.las', 100, 10, 175, -37, 0, 176, -36, 1, 'EPSG:4326', "
            "'[[175,-37],[176,-37],[176,-36],[175,-36],[175,-37]]', 'x', 1, '[]', 'k', "
            "'layer_t1', 'k', '2026-12-02T10:00:01Z')",
            (project["id"], project["id"]),
        )
        alice_id = db.execute("SELECT id FROM users WHERE username = 'alice'").fetchone()["id"]
        db.execute(
            "INSERT INTO sites "
            "(id, project_id, layer_id, name, crs, polygon_wgs84, polygon_crs, recipe, "
            "dataset_id, status, error, point_count, bounds, tile_ids, created_by, "
            "created_at, updated_at) "
            "VALUES ('s1', ?, 'layer_t1', 'A', 'EPSG:4326', '[]', '[]', '{}', "
            "NULL, 'empty', NULL, NULL, NULL, '[]', ?, 'now', 'now')",
            (project["id"], alice_id),
        )

        listed = self.viewer.get("/api/projects").json()[0]

        self.assertEqual((2, 1), (listed["tileCount"], listed["siteCount"]))
