from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from auth_fixtures import build_secured_app, signed_in

from app.db import connect


class FootprintsTest(unittest.TestCase):
    def test_returns_tile_and_survey_features_with_wgs84_properties(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        app = build_secured_app(root)
        client = signed_in(self, app, "alice")
        project = client.post("/api/projects", json={"name": "Survey"}).json()
        db = connect(root / "app.db")
        self.addCleanup(db.close)
        db.execute(
            "INSERT INTO tiles (id, project_id, filename, size_bytes, point_count, crs, "
            "min_x, min_y, min_z, max_x, max_y, max_z, year, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "tile_one",
                project["id"],
                "CL2_BA30_2024_1000_3139.las",
                500,
                10,
                "EPSG:4326",
                174,
                -37,
                0,
                175,
                -36,
                1,
                2024,
                "2026-12-02T10:00:00Z",
            ),
        )

        response = client.get(f"/api/projects/{project['id']}/footprints")

        self.assertEqual(200, response.status_code, response.text)
        body = response.json()
        self.assertEqual("FeatureCollection", body["type"])
        self.assertEqual(["tile", "layer"], [f["properties"]["kind"] for f in body["features"]])
        tile, layer = body["features"]
        self.assertEqual("EPSG:4326", tile["properties"]["crs"])
        self.assertEqual([174.0, -37.0], tile["geometry"]["coordinates"][0][0])
        self.assertTrue(layer["properties"]["isDefault"])
        self.assertEqual(1, layer["properties"]["tileCount"])
        self.assertGreater(layer["properties"]["areaKm2"], 1_000)

    def test_unknown_project_returns_not_found(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        app = build_secured_app(Path(temporary.name))
        client = signed_in(self, app, "alice")

        response = client.get("/api/projects/prj_missing/footprints")

        self.assertEqual(404, response.status_code)


if __name__ == "__main__":
    unittest.main()
