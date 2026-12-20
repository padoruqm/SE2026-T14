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


class AnnotationsContractTest(unittest.TestCase):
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
            ("/api/projects/{id}/annotations", "get", ["200", "401", "404"]),
            (
                "/api/projects/{id}/annotations",
                "post",
                ["201", "401", "403", "404", "409", "422"],
            ),
            ("/api/projects/{id}/annotations/export", "get", ["200", "401", "404", "422"]),
            (
                "/api/annotations/{id}",
                "patch",
                ["200", "401", "403", "404", "409", "422"],
            ),
            ("/api/annotations/{id}", "delete", ["204", "401", "403", "404", "409"]),
        ]
        for path, method, statuses in expected:
            with self.subTest(route=f"{method} {path}"):
                contract = self._operation(self.spec, path, method)["responses"]
                implemented = self._operation(self.implemented, path, method)["responses"]
                for status in statuses:
                    self.assertIn(status, contract)
                    self.assertIn(status, implemented)

    def test_the_export_declares_both_media_types(self) -> None:
        path = "/api/projects/{id}/annotations/export"
        for document in (self.spec, self.implemented):
            content = self._operation(document, path, "get")["responses"]["200"]["content"]
            self.assertIn("application/vnd.google-earth.kml+xml", content)
            self.assertIn("text/csv", content)

    def test_schemas_have_the_contract_fields(self) -> None:
        schemas = self.spec["components"]["schemas"]
        implemented = self.implemented["components"]["schemas"]
        pairs = {
            "Annotation": "AnnotationResponse",
            "AnnotationCreate": "AnnotationCreate",
            "AnnotationUpdate": "AnnotationUpdate",
        }
        for contract_name, implemented_name in pairs.items():
            with self.subTest(schema=contract_name):
                self.assertEqual(
                    set(schemas[contract_name]["properties"]),
                    set(implemented[implemented_name]["properties"]),
                )
                self.assertEqual(
                    set(schemas[contract_name].get("required", [])),
                    set(implemented[implemented_name].get("required", [])),
                )

    def test_measurement_schemas_match(self) -> None:
        schemas = self.spec["components"]["schemas"]
        implemented = self.implemented["components"]["schemas"]
        for name in ("AnnotationMeasurements", "SegmentMeasurement"):
            with self.subTest(schema=name):
                self.assertEqual(
                    set(schemas[name]["properties"]), set(implemented[name]["properties"])
                )
                self.assertEqual(set(schemas[name]["required"]), set(implemented[name]["required"]))
        self.assertEqual(["point", "line", "polygon"], schemas["AnnotationKind"]["enum"])

    def test_crs_required_is_a_conflict_here(self) -> None:
        codes = self.spec["components"]["schemas"]["ErrorCode"]["enum"]

        self.assertIn(errors.ProjectCrsRequiredError.code, codes)
        self.assertEqual(409, errors.ProjectCrsRequiredError.status_code)


if __name__ == "__main__":
    unittest.main()
