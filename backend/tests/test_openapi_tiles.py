from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

import yaml

from app.core import errors
from app.core.config import Settings
from app.main import create_app

SPEC_PATH = Path(__file__).resolve().parents[2] / "openapi" / "openapi.yaml"


def _normal(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "{}", path)


class TilesContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
        cls.temporary_directory = tempfile.TemporaryDirectory()
        settings = Settings(storage_root=Path(cls.temporary_directory.name), max_upload_bytes=1024)
        cls.implemented = create_app(settings).openapi()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temporary_directory.cleanup()

    def _operation(self, document: dict, path: str, method: str) -> dict:
        paths = {_normal(p): item for p, item in document["paths"].items()}
        return paths[_normal(path)][method]

    def test_routes_and_statuses_match(self) -> None:
        expected = [
            ("/api/projects/{id}/tiles", "get", ["200", "401", "404"]),
            (
                "/api/projects/{id}/tiles",
                "post",
                ["201", "401", "403", "404", "409", "413", "415", "422"],
            ),
            (
                "/api/projects/{id}/tiles/{tileId}",
                "delete",
                ["204", "401", "403", "404", "409"],
            ),
            ("/api/projects/{id}/footprints", "get", ["200", "401", "404"]),
        ]
        for path, method, statuses in expected:
            with self.subTest(route=f"{method} {path}"):
                contract = self._operation(self.spec, path, method)["responses"]
                implemented = self._operation(self.implemented, path, method)["responses"]
                for status in statuses:
                    self.assertIn(status, contract)
                    self.assertIn(status, implemented)

    def test_schemas_have_the_contract_fields(self) -> None:
        schemas = self.spec["components"]["schemas"]
        implemented = self.implemented["components"]["schemas"]
        pairs = {
            "Tile": "TileResponse",
            "TileFootprintProperties": "TileFootprintProperties",
            "LayerFootprintProperties": "LayerFootprintProperties",
            "TileOverlap": "OverlapResponse",
            "Layer": "LayerResponse",
            "FootprintFeature": "FootprintFeature",
            "FootprintCollection": "FootprintCollection",
            "PolygonGeometry": "PolygonGeometry",
        }
        for contract_name, implemented_name in pairs.items():
            with self.subTest(schema=contract_name):
                self.assertEqual(
                    set(schemas[contract_name]["properties"]),
                    set(implemented[implemented_name]["properties"]),
                )
                self.assertEqual(
                    set(schemas[contract_name]["required"]),
                    set(implemented[implemented_name]["required"]),
                )

    def test_the_new_error_code_is_documented_and_implemented(self) -> None:
        codes = self.spec["components"]["schemas"]["ErrorCode"]["enum"]

        self.assertIn(errors.CrsRequiredError.code, codes)
        self.assertEqual("CRS_REQUIRED", errors.CrsRequiredError.code)
        self.assertEqual(422, errors.CrsRequiredError.status_code)


if __name__ == "__main__":
    unittest.main()
