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


class SitesContractTest(unittest.TestCase):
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
        write = ["401", "403", "404", "409"]
        expected = [
            ("/api/projects/{id}/sites", "get", ["200", "401", "404"]),
            ("/api/projects/{id}/sites", "post", ["201", *write, "422"]),
            ("/api/sites/{id}", "get", ["200", "401", "404"]),
            ("/api/sites/{id}", "patch", ["200", *write, "422"]),
            ("/api/sites/{id}", "delete", ["204", *write]),
            ("/api/sites/{id}/build", "post", ["202", *write]),
            ("/api/sites/{id}/exports", "post", ["202", *write, "422"]),
            ("/api/exports", "get", ["200", "401"]),
            ("/api/exports/{id}", "get", ["200", "401", "404"]),
            ("/api/exports/{id}", "patch", ["200", *write, "422"]),
            ("/api/exports/{id}", "delete", ["204", *write]),
            ("/api/exports/{id}/download", "get", ["200", "206", "401", "404", "410"]),
            ("/api/projects/{id}", "delete", ["204", *write]),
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
            "Site": "SiteResponse",
            "SiteCreate": "SiteCreate",
            "SiteUpdate": "SiteUpdate",
            "Export": "ExportResponse",
            "ExportCreate": "ExportCreate",
            "ExportUpdate": "ExportUpdate",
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

    def test_job_types_and_site_statuses_match(self) -> None:
        schemas = self.spec["components"]["schemas"]
        implemented = self.implemented["components"]["schemas"]

        self.assertEqual(
            schemas["Job"]["properties"]["type"]["enum"],
            implemented["JobResponse"]["properties"]["type"]["enum"],
        )
        self.assertEqual(
            schemas["SiteStatus"]["enum"],
            implemented["SiteResponse"]["properties"]["status"]["enum"],
        )
        self.assertEqual(
            {"classFilter", "box", "polygon"},
            {
                schemas[ref.rsplit("/", 1)[1]]["properties"]["type"]["const"]
                for ref in schemas["Recipe"]["properties"]["ops"]["items"]["discriminator"][
                    "mapping"
                ].values()
            },
        )


if __name__ == "__main__":
    unittest.main()
