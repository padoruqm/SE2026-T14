from __future__ import annotations

import base64
import tempfile
import unittest
from pathlib import Path

from auth_fixtures import secured_settings, signed_in
from las_fixtures import Vlr, build_las, geotiff_key_directory

from app.db import connect
from app.main import create_app

CRS_VLR = Vlr(
    "LASF_Projection",
    34735,
    geotiff_key_directory((1024, 1), (2048, 4326)),
)


class TilesApiTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.app = create_app(
            secured_settings(self.root, max_upload_bytes=512),
        )
        self.editor = signed_in(self, self.app, "alice")
        self.viewer = signed_in(self, self.app, "vera")
        response = self.editor.post("/api/projects", json={"name": "Auckland"})
        self.project_id = response.json()["id"]
        self.editor.post(f"/api/projects/{self.project_id}/lock")

    @staticmethod
    def _las(*, crs: bool = True, year: int = 2024, payload: bytes = b"") -> bytes:
        return build_las(
            point_count=12,
            min_xyz=(174.0, -37.0, 0.0),
            max_xyz=(175.0, -36.0, 12.0),
            vlrs=(CRS_VLR,) if crs else (),
            creation_year=year,
            payload=payload,
        )

    def _upload(self, filename: str = "CL2_BA30_2024_1000_3139.las", data: bytes | None = None):
        return self.editor.post(
            f"/api/projects/{self.project_id}/tiles",
            files={"file": (filename, data or self._las(), "application/octet-stream")},
        )

    def test_upload_lists_and_deletes_tile_and_updates_project_layers(self) -> None:
        uploaded = self._upload()

        self.assertEqual(201, uploaded.status_code, uploaded.text)
        tile = uploaded.json()
        self.assertEqual(("EPSG:4326", 2024), (tile["crs"], tile["year"]))
        self.assertEqual("CL2_BA30", tile["layerLabel"])
        tile_path = self.root / "projects" / self.project_id / "tiles" / f"{tile['id']}.las"
        self.assertEqual(self._las(), tile_path.read_bytes())

        project = self.editor.get(f"/api/projects/{self.project_id}").json()
        self.assertEqual(("EPSG:4326", 1), (project["crs"], project["tileCount"]))
        self.assertEqual(tile["layerId"], project["defaultLayerId"])
        self.assertEqual(1, project["layers"][0]["tileCount"])
        self.assertEqual(
            [tile["id"]],
            [
                entry["id"]
                for entry in self.editor.get(f"/api/projects/{self.project_id}/tiles").json()
            ],
        )

        deleted = self.editor.delete(f"/api/projects/{self.project_id}/tiles/{tile['id']}")

        self.assertEqual(204, deleted.status_code)
        empty_project = self.editor.get(f"/api/projects/{self.project_id}").json()
        self.assertEqual(
            (None, 0, None, []),
            (
                empty_project["crs"],
                empty_project["tileCount"],
                empty_project["defaultLayerId"],
                empty_project["layers"],
            ),
        )

    def test_upload_requires_crs_and_does_not_keep_the_file(self) -> None:
        response = self._upload(data=self._las(crs=False))

        self.assertEqual(422, response.status_code)
        self.assertEqual("CRS_REQUIRED", response.json()["error"]["code"])
        db = connect(self.root / "app.db")
        self.addCleanup(db.close)
        self.assertEqual(0, db.execute("SELECT COUNT(*) FROM tiles").fetchone()[0])
        tile_dir = self.root / "projects" / self.project_id / "tiles"
        self.assertEqual([], list(tile_dir.glob("*")))

    def test_duplicate_filename_is_rejected_case_insensitively(self) -> None:
        first = self._upload("Survey.LAS")
        duplicate = self._upload("survey.las")

        self.assertEqual(201, first.status_code)
        self.assertEqual(409, duplicate.status_code)
        self.assertEqual("DUPLICATE_TILE", duplicate.json()["error"]["code"])

    def test_oversized_upload_is_rejected_without_a_tile_record(self) -> None:
        response = self._upload(data=self._las(payload=b"x" * 300))

        self.assertEqual(413, response.status_code)
        self.assertEqual("FILE_TOO_LARGE", response.json()["error"]["code"])
        db = connect(self.root / "app.db")
        self.addCleanup(db.close)
        self.assertEqual(0, db.execute("SELECT COUNT(*) FROM tiles").fetchone()[0])

    def test_write_needs_editor_role_and_project_lock(self) -> None:
        viewer_response = self.viewer.post(
            f"/api/projects/{self.project_id}/tiles",
            files={"file": ("tile.las", self._las(), "application/octet-stream")},
        )
        other_project = self.editor.post("/api/projects", json={"name": "Unlocked"}).json()
        unlocked_response = self.editor.post(
            f"/api/projects/{other_project['id']}/tiles",
            files={"file": ("tile.las", self._las(), "application/octet-stream")},
        )

        self.assertEqual(403, viewer_response.status_code)
        self.assertEqual(409, unlocked_response.status_code)
        self.assertEqual("LOCKED", unlocked_response.json()["error"]["code"])

    def test_inspect_returns_footprint_layer_and_status_for_each_file(self) -> None:
        valid = self._las()
        no_crs = self._las(crs=False)
        response = self.editor.post(
            "/api/inspect",
            json={
                "files": [
                    {
                        "name": "new_tile_1.las",
                        "size": len(valid),
                        "head": base64.b64encode(valid).decode(),
                    },
                    {"name": "unknown.txt", "size": 1, "head": ""},
                    {
                        "name": "missing.laz",
                        "size": len(no_crs),
                        "head": base64.b64encode(no_crs).decode(),
                    },
                ]
            },
        )

        self.assertEqual(200, response.status_code, response.text)
        body = response.json()
        self.assertEqual(
            ["ok", "unsupported", "no_crs"], [entry["status"] for entry in body["files"]]
        )
        self.assertEqual(1, len(body["layers"]))
        self.assertEqual([0], body["layers"][0]["fileIndexes"])
        self.assertEqual(65, len(body["files"][0]["footprint"]))

    def test_openapi_contract_exposes_tile_and_inspect_routes(self) -> None:
        document = self.app.openapi()

        self.assertIn("/api/inspect", document["paths"])
        self.assertIn("/api/projects/{project_id}/tiles", document["paths"])
        self.assertIn("/api/projects/{project_id}/footprints", document["paths"])
        self.assertIn(
            "201",
            document["paths"]["/api/projects/{project_id}/tiles"]["post"]["responses"],
        )


if __name__ == "__main__":
    unittest.main()
