from __future__ import annotations

import inspect
import re
import tempfile
import unittest
from pathlib import Path

import yaml

from app.core import errors
from app.core.config import Settings
from app.main import create_app

SPEC_PATH = Path(__file__).resolve().parents[2] / "openapi" / "openapi.yaml"


def _properties(schema: dict) -> set[str]:
    return set(schema["properties"])


class OpenApiContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
        cls.temporary_directory = tempfile.TemporaryDirectory()
        settings = Settings(storage_root=Path(cls.temporary_directory.name), max_upload_bytes=1024)
        app = create_app(settings)
        cls.implemented = app.openapi()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temporary_directory.cleanup()

    def test_upload_route_is_documented_in_the_contract(self) -> None:
        self.assertIn("/api/upload", self.spec["paths"])
        self.assertIn("/api/upload", self.implemented["paths"])

    def test_upload_declares_the_same_success_and_error_statuses(self) -> None:
        contract = self.spec["paths"]["/api/upload"]["post"]["responses"]
        implemented = self.implemented["paths"]["/api/upload"]["post"]["responses"]

        for status in ("201", "413", "415", "422"):
            self.assertIn(status, contract)
            self.assertIn(status, implemented)

    def test_convert_and_job_routes_match_the_contract(self) -> None:
        expected = {
            ("/api/pointcloud/{id}/convert", "post", "202"),
            ("/api/job/{id}", "get", "200"),
        }

        for path, method, status in expected:
            contract = self.spec["paths"][path][method]["responses"]
            implemented_path = path.replace("{id}", "{point_cloud_id}")
            if "job" in path:
                implemented_path = path.replace("{id}", "{job_id}")
            implemented = self.implemented["paths"][implemented_path][method]["responses"]
            self.assertIn(status, contract)
            self.assertIn(status, implemented)
            self.assertIn("404", implemented)

    def test_point_cloud_detail_route_matches_the_contract(self) -> None:
        contract = self.spec["paths"]["/api/pointcloud/{id}"]["get"]["responses"]
        implemented = self.implemented["paths"]["/api/pointcloud/{point_cloud_id}"]["get"][
            "responses"
        ]

        for status in ("200", "404", "410"):
            self.assertIn(status, contract)
            self.assertIn(status, implemented)

    def test_list_route_matches_the_contract(self) -> None:
        contract = self.spec["paths"]["/api/pointcloud"]["get"]
        implemented = self.implemented["paths"]["/api/pointcloud"]["get"]

        self.assertIn("200", contract["responses"])
        self.assertIn("200", implemented["responses"])
        self.assertEqual(
            "#/components/schemas/PointCloudDetail",
            contract["responses"]["200"]["content"]["application/json"]["schema"]["items"]["$ref"],
        )
        self.assertEqual(
            "#/components/schemas/PointCloudDetailResponse",
            implemented["responses"]["200"]["content"]["application/json"]["schema"]["items"][
                "$ref"
            ],
        )

    def test_delete_route_matches_the_contract(self) -> None:
        contract = self.spec["paths"]["/api/pointcloud/{id}"]["delete"]["responses"]
        implemented = self.implemented["paths"]["/api/pointcloud/{point_cloud_id}"]["delete"][
            "responses"
        ]

        for status in ("204", "404", "409"):
            self.assertIn(status, contract)
            self.assertIn(status, implemented)
        self.assertNotIn("content", implemented["204"])

    def test_download_route_matches_the_binary_contract(self) -> None:
        contract = self.spec["paths"]["/api/pointcloud/{id}/download"]["get"]
        implemented = self.implemented["paths"]["/api/pointcloud/{point_cloud_id}/download"]["get"]

        for status in ("200", "404", "409", "410", "500"):
            self.assertIn(status, contract["responses"])
            self.assertIn(status, implemented["responses"])

        media_type = "application/octet-stream"
        self.assertIn(media_type, contract["responses"]["200"]["content"])
        self.assertIn(media_type, implemented["responses"]["200"]["content"])
        self.assertEqual(
            "binary",
            contract["responses"]["200"]["content"][media_type]["schema"]["format"],
        )

    def test_point_cloud_detail_has_the_contract_fields(self) -> None:
        schemas = self.spec["components"]["schemas"]
        contract = _properties(schemas["PointCloud"]) | _properties(
            schemas["PointCloudDetail"]["allOf"][1]
        )
        implemented = self.implemented["components"]["schemas"]["PointCloudDetailResponse"]

        self.assertEqual(contract, _properties(implemented))

    def test_point_cloud_statuses_match_the_contract(self) -> None:
        contract = self.spec["components"]["schemas"]["PointCloudStatus"]["enum"]
        implemented = self.implemented["components"]["schemas"]["PointCloudDetailResponse"][
            "properties"
        ]["status"]["enum"]

        self.assertEqual(contract, implemented)

    def test_crop_route_matches_the_contract(self) -> None:
        contract = self.spec["paths"]["/api/pointcloud/{id}/crop"]["post"]["responses"]
        implemented = self.implemented["paths"]["/api/pointcloud/{point_cloud_id}/crop"]["post"][
            "responses"
        ]

        for status in ("202", "404", "409", "410", "422"):
            self.assertIn(status, contract)
            self.assertIn(status, implemented)

    def test_crop_request_has_the_contract_fields(self) -> None:
        schemas = self.spec["components"]["schemas"]
        implemented = self.implemented["components"]["schemas"]

        self.assertEqual(
            _properties(schemas["CropRequest"]), _properties(implemented["CropRequest"])
        )
        self.assertEqual(_properties(schemas["Bounds"]), _properties(implemented["CropBounds"]))
        self.assertEqual(
            schemas["CropRequest"]["properties"]["outputFormat"]["enum"],
            implemented["CropRequest"]["properties"]["outputFormat"]["enum"],
        )

    def test_job_response_has_the_contract_fields(self) -> None:
        contract = self.spec["components"]["schemas"]["Job"]
        implemented = self.implemented["components"]["schemas"]["JobResponse"]

        self.assertEqual(_properties(contract), _properties(implemented))

    def test_job_states_match_the_contract(self) -> None:
        contract = self.spec["components"]["schemas"]["JobState"]["enum"]
        implemented = self.implemented["components"]["schemas"]["JobState"]["enum"]

        self.assertEqual(contract, implemented)

    def test_export_routes_and_schema_match_the_contract(self) -> None:
        routes = [
            ("/api/sites/{siteId}/exports", "post", ("202", "401", "403", "404", "409", "422")),
            (
                "/api/projects/{projectId}/exports",
                "get",
                ("200", "401", "404", "500"),
            ),
            (
                "/api/projects/{projectId}/exports/zip",
                "post",
                ("200", "401", "404", "409", "422", "500"),
            ),
            ("/api/exports/{exportId}", "get", ("200", "401", "404", "410")),
            (
                "/api/exports/{exportId}/download",
                "get",
                ("200", "401", "404", "409", "410"),
            ),
            ("/api/exports/{exportId}", "delete", ("204", "401", "403", "404", "409")),
        ]
        implemented_paths = {
            re.sub(r"\{[^}]+\}", "{}", path): path for path in self.implemented["paths"]
        }
        for path, method, statuses in routes:
            with self.subTest(route=f"{method} {path}"):
                key = re.sub(r"\{[^}]+\}", "{}", path)
                contract_responses = self.spec["paths"][path][method]["responses"]
                implemented_responses = self.implemented["paths"][implemented_paths[key]][method][
                    "responses"
                ]
                for status in statuses:
                    self.assertIn(status, contract_responses)
                    self.assertIn(status, implemented_responses)

        self.assertEqual(
            _properties(self.spec["components"]["schemas"]["Export"]),
            _properties(self.implemented["components"]["schemas"]["ExportResponse"]),
        )
        self.assertIn(
            "export",
            self.implemented["components"]["schemas"]["JobResponse"]["properties"]["type"][
                "enum"
            ],
        )

    def test_point_cloud_response_has_the_contract_fields(self) -> None:
        contract = self.spec["components"]["schemas"]["PointCloud"]
        implemented = self.implemented["components"]["schemas"]["PointCloudResponse"]

        self.assertEqual(_properties(contract), _properties(implemented))
        contract_metadata = self.spec["components"]["schemas"]["PointCloudMetadata"]
        implemented_metadata = self.implemented["components"]["schemas"]["PointCloudMetadata"]
        self.assertEqual(_properties(contract_metadata), _properties(implemented_metadata))
        self.assertEqual(
            _properties(self.spec["components"]["schemas"]["Bounds"]),
            _properties(self.implemented["components"]["schemas"]["Bounds"]),
        )

    def test_error_envelope_matches_the_contract(self) -> None:
        contract = self.spec["components"]["schemas"]["ErrorResponse"]["properties"]
        implemented = self.implemented["components"]["schemas"]

        self.assertEqual({"error"}, set(contract))
        self.assertEqual(_properties(contract["error"]), _properties(implemented["ErrorBody"]))

    def test_every_backend_error_code_is_in_the_contract(self) -> None:
        documented = set(self.spec["components"]["schemas"]["ErrorCode"]["enum"])
        raised = {
            cls.code
            for _, cls in inspect.getmembers(errors, inspect.isclass)
            if issubclass(cls, errors.AppError)
        }
        raised |= set(errors._HTTP_STATUS_CODES.values())
        raised |= {"VALIDATION_ERROR"}

        self.assertLessEqual(raised, documented)
