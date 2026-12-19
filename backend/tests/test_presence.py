from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from auth_fixtures import FakeClock, anonymous, build_secured_app, signed_in


class PresenceTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.root = Path(temporary_directory.name)
        self.clock = FakeClock()
        self.app = build_secured_app(self.root, self.clock)
        self.alice = signed_in(self, self.app, "alice")
        self.vera = signed_in(self, self.app, "vera")

    def _project(self, name: str) -> str:
        response = self.alice.post("/api/projects", json={"name": name})
        self.assertEqual(201, response.status_code, response.text)
        return str(response.json()["id"])

    def _person(self, username: str) -> dict:
        people = self.vera.get("/api/presence").json()
        return next(p for p in people if p["username"] == username)

    def test_reports_where_each_person_is(self) -> None:
        harbour = self._project("Harbour")
        response = self.alice.post("/api/presence", json={"view": "map", "projectId": harbour})
        self.assertEqual(204, response.status_code, response.text)

        alice = self._person("alice")
        self.assertTrue(alice["online"])
        self.assertEqual(
            ("map", harbour, "Harbour"),
            tuple(alice["place"][k] for k in ("view", "projectId", "projectName")),
        )
        self.assertIsNone(alice["editing"])
        self.assertEqual([], alice["editingProjects"])
        self.assertFalse(self._person("vera")["online"])

        self.clock.advance(66)
        self.assertFalse(self._person("alice")["online"])
        self.assertIsNone(self._person("alice")["place"])

    def test_the_admin_is_listed_as_admin(self) -> None:
        admin = anonymous(self, self.app)
        login = admin.post("/api/auth/login", json={"username": "admin", "password": "admin"})
        self.assertEqual(200, login.status_code, login.text)
        self.assertEqual(204, admin.post("/api/presence", json={"view": "map"}).status_code)

        self.assertEqual("admin", self._person("admin")["role"])
        self.assertEqual("editor", self._person("alice")["role"])
        self.assertEqual("viewer", self._person("vera")["role"])

    def test_every_lock_a_person_holds_is_listed_the_latest_first(self) -> None:
        harbour = self._project("Harbour")
        beach = self._project("Beach")
        self.assertEqual(200, self.alice.post(f"/api/projects/{harbour}/lock").status_code)
        self.clock.advance(5)
        self.assertEqual(200, self.alice.post(f"/api/projects/{beach}/lock").status_code)

        alice = self._person("alice")
        self.assertEqual(
            [(beach, "Beach"), (harbour, "Harbour")],
            [(e["projectId"], e["projectName"]) for e in alice["editingProjects"]],
        )
        self.assertEqual(beach, alice["editing"]["projectId"])

        # A lease that ran out is not listed.
        self.clock.advance(600)
        self.assertEqual([], self._person("alice")["editingProjects"])
        self.assertIsNone(self._person("alice")["editing"])


if __name__ == "__main__":
    unittest.main()
