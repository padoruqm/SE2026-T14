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


def _properties(schema: dict) -> set[str]:
    return set(schema["properties"])


class AuthAndProjectsContractTest(unittest.TestCase):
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

    def test_routes_and_success_statuses_match(self) -> None:
        expected = [
            ("/api/auth/login", "post", "200"),
            ("/api/auth/logout", "post", "204"),
            ("/api/auth/me", "get", "200"),
            ("/api/limits", "get", "200"),
            ("/api/projects", "get", "200"),
            ("/api/projects", "post", "201"),
            ("/api/projects/{id}", "get", "200"),
            ("/api/projects/{id}", "patch", "200"),
            ("/api/projects/{id}", "delete", "204"),
            ("/api/projects/{id}/lock", "post", "200"),
            ("/api/projects/{id}/lock", "delete", "204"),
            ("/api/projects/{id}/lock/heartbeat", "post", "200"),
        ]
        for path, method, status in expected:
            with self.subTest(route=f"{method} {path}"):
                contract = self._operation(self.spec, path, method)["responses"]
                implemented = self._operation(self.implemented, path, method)["responses"]

                self.assertIn(status, contract)
                self.assertIn(status, implemented)

    def test_error_statuses_of_the_contract_are_implemented(self) -> None:
        for path, item in self.spec["paths"].items():
            if not (path.startswith("/api/projects") or path.startswith("/api/auth")):
                continue
            for method, operation in item.items():
                with self.subTest(route=f"{method} {path}"):
                    implemented = self._operation(self.implemented, path, method)["responses"]
                    for status in operation["responses"]:
                        if status != "500":
                            self.assertIn(status, implemented)

    def test_login_is_the_only_open_operation_of_the_contract_besides_health(self) -> None:
        self.assertEqual([{"cookieAuth": []}], self.spec["security"])
        self.assertEqual([], self._operation(self.spec, "/api/auth/login", "post")["security"])
        self.assertEqual(
            "pce_session", self.spec["components"]["securitySchemes"]["cookieAuth"]["name"]
        )

    def test_schemas_have_the_contract_fields(self) -> None:
        schemas = self.spec["components"]["schemas"]
        implemented = self.implemented["components"]["schemas"]
        pairs = {
            "Project": "ProjectResponse",
            "Lock": "LockResponse",
            "User": "UserResponse",
            "Session": "SessionResponse",
            "Limits": "LimitsResponse",
            "LoginRequest": "LoginRequest",
            "ProjectCreate": "ProjectCreate",
            "ProjectUpdate": "ProjectUpdate",
        }
        for contract_name, implemented_name in pairs.items():
            with self.subTest(schema=contract_name):
                self.assertEqual(
                    _properties(schemas[contract_name]),
                    _properties(implemented[implemented_name]),
                )

    def test_enums_match(self) -> None:
        schemas = self.spec["components"]["schemas"]
        implemented = self.implemented["components"]["schemas"]["ProjectResponse"]

        self.assertEqual(
            schemas["ProjectStatus"]["enum"], implemented["properties"]["status"]["enum"]
        )
