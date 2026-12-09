from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

import yaml

from app.core.config import Settings
from app.main import create_app

SPEC_PATH = Path(__file__).resolve().parents[2] / "openapi" / "openapi.yaml"


def _normal(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "{}", path)


class TileOpenApiContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
        cls.temporary = tempfile.TemporaryDirectory()
        cls.implemented = create_app(
            Settings(storage_root=Path(cls.temporary.name), max_upload_bytes=1024)
        ).openapi()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temporary.cleanup()

    def test_tile_and_inspection_routes_are_in_the_contract(self) -> None:
        paths = {_normal(path): value for path, value in self.spec["paths"].items()}
        implemented = {_normal(path): value for path, value in self.implemented["paths"].items()}
        expected = {
            ("/api/inspect", "post", "200"),
            ("/api/projects/{}/tiles", "get", "200"),
            ("/api/projects/{}/tiles", "post", "201"),
            ("/api/projects/{}/tiles/{}", "delete", "204"),
            ("/api/projects/{}/footprints", "get", "200"),
        }

        for path, method, status_code in expected:
            with self.subTest(route=f"{method} {path}"):
                self.assertIn(path, paths)
                self.assertIn(path, implemented)
                self.assertIn(status_code, paths[path][method]["responses"])
                self.assertIn(status_code, implemented[path][method]["responses"])

    def test_project_contract_includes_default_survey_metadata(self) -> None:
        expected = set(self.spec["components"]["schemas"]["Project"]["properties"])
        actual = set(self.implemented["components"]["schemas"]["ProjectResponse"]["properties"])

        self.assertEqual(expected, actual)
        self.assertTrue({"crs", "tileCount", "defaultLayerId", "layers"} <= actual)

    def test_tile_error_codes_are_documented(self) -> None:
        documented = set(self.spec["components"]["schemas"]["ErrorCode"]["enum"])

        self.assertIn("CRS_REQUIRED", documented)
        self.assertIn("DUPLICATE_TILE", documented)


if __name__ == "__main__":
    unittest.main()
