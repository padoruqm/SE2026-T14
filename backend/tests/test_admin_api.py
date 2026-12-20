from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from auth_fixtures import FakeClock, anonymous, build_secured_app, signed_in

from app.db.connection import connect


def as_admin(case: unittest.TestCase, app):
    client = anonymous(case, app)
    response = client.post("/api/auth/login", json={"username": "admin", "password": "admin"})
    assert response.status_code == 200, response.text
    return client


class AdminApiTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.clock = FakeClock()
        self.app = build_secured_app(self.root, self.clock)
        self.admin = as_admin(self, self.app)

    def _account(self, username: str) -> dict:
        accounts = self.admin.get("/api/admin/users").json()
        return next(a for a in accounts if a["username"] == username)

    def test_the_first_start_makes_an_admin_who_lists_the_accounts(self) -> None:
        me = self.admin.get("/api/auth/me").json()["user"]
        self.assertEqual(("admin", "admin", None), (me["username"], me["role"], me["impersonator"]))
        names = {a["username"]: a["role"] for a in self.admin.get("/api/admin/users").json()}
        self.assertEqual(
            {"admin": "admin", "alice": "editor", "bob": "editor", "vera": "viewer"}, names
        )

    def test_only_admins_reach_the_admin_routes(self) -> None:
        for username in ("alice", "vera"):
            client = signed_in(self, self.app, username)
            self.assertEqual(403, client.get("/api/admin/users").status_code)
            self.assertEqual(403, client.get("/api/admin/server").status_code)

    def test_accounts_are_made_changed_disabled_and_deleted(self) -> None:
        made = self.admin.post(
            "/api/admin/users", json={"username": "dora", "role": "viewer", "password": "d"}
        )
        self.assertEqual(201, made.status_code, made.text)
        dora = made.json()
        self.assertEqual(
            409,
            self.admin.post(
                "/api/admin/users", json={"username": "dora", "role": "viewer", "password": "x"}
            ).status_code,
        )

        promoted = self.admin.patch(f"/api/admin/users/{dora['id']}", json={"role": "editor"})
        self.assertEqual("editor", promoted.json()["role"])

        self.admin.patch(f"/api/admin/users/{dora['id']}", json={"disabled": True})
        refused = anonymous(self, self.app).post(
            "/api/auth/login", json={"username": "dora", "password": "d"}
        )
        self.assertEqual(401, refused.status_code)

        self.assertEqual(204, self.admin.delete(f"/api/admin/users/{dora['id']}").status_code)
        self.assertNotIn("dora", [a["username"] for a in self.admin.get("/api/admin/users").json()])

    def test_a_password_reset_signs_the_account_out(self) -> None:
        alice = signed_in(self, self.app, "alice")
        account = self._account("alice")
        self.admin.patch(f"/api/admin/users/{account['id']}", json={"password": "new"})

        self.assertEqual(401, alice.get("/api/auth/me").status_code)
        again = anonymous(self, self.app).post(
            "/api/auth/login", json={"username": "alice", "password": "new"}
        )
        self.assertEqual(200, again.status_code)

    def test_the_admin_keeps_its_role_and_account(self) -> None:
        admin = self._account("admin")
        self.assertEqual(
            409,
            self.admin.patch(
                f"/api/admin/users/{admin['id']}", json={"role": "viewer"}
            ).status_code,
        )
        self.assertEqual(409, self.admin.delete(f"/api/admin/users/{admin['id']}").status_code)

    def test_there_is_only_one_admin(self) -> None:
        made = self.admin.post(
            "/api/admin/users", json={"username": "ada", "role": "admin", "password": "a"}
        )
        self.assertEqual(409, made.status_code)
        alice = self._account("alice")
        promoted = self.admin.patch(f"/api/admin/users/{alice['id']}", json={"role": "admin"})
        self.assertEqual(409, promoted.status_code)
        self.assertEqual("There is only one admin account", promoted.json()["error"]["message"])
        admin = self._account("admin")
        disabled = self.admin.patch(f"/api/admin/users/{admin['id']}", json={"disabled": True})
        self.assertEqual(409, disabled.status_code)
        # The database holds the line too.
        db = connect(self.root / "app.db")
        self.addCleanup(db.close)
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("UPDATE users SET is_admin = 1 WHERE username = 'alice'")

    def test_acting_as_a_viewer_gives_its_rights_and_logs_the_admin(self) -> None:
        self.assertEqual(
            204, self.admin.post("/api/admin/impersonate", json={"username": "vera"}).status_code
        )
        me = self.admin.get("/api/auth/me").json()["user"]
        self.assertEqual(
            ("vera", "viewer", {"username": "admin"}),
            (me["username"], me["role"], me["impersonator"]),
        )

        refused = self.admin.post("/api/projects", json={"name": "Nope"})
        self.assertEqual(403, refused.status_code)
        # The admin page stays open to the admin behind the acting.
        self.assertEqual(200, self.admin.get("/api/admin/users").status_code)

        self.assertEqual(204, self.admin.delete("/api/admin/impersonate").status_code)
        self.assertEqual("admin", self.admin.get("/api/auth/me").json()["user"]["username"])

        log = self.admin.get("/api/admin/audit").json()
        create = next(entry for entry in log if entry["action"] == "create project")
        self.assertEqual(
            ("admin", "vera", 403, "Nope"),
            (create["actor"], create["actingAs"], create["status"], create["targetName"]),
        )

    def test_acting_as_an_editor_writes_as_the_editor(self) -> None:
        self.admin.post("/api/admin/impersonate", json={"username": "alice"})
        made = self.admin.post("/api/projects", json={"name": "By alice"})
        self.assertEqual(201, made.status_code, made.text)
        self.assertEqual("alice", made.json()["createdBy"])

    def test_five_failed_sign_ins_are_followed_by_a_pause(self) -> None:
        client = anonymous(self, self.app)
        statuses = [
            client.post(
                "/api/auth/login", json={"username": "bob", "password": "wrong"}
            ).status_code
            for _ in range(6)
        ]
        self.assertEqual([401] * 5 + [429], statuses)
        self.assertEqual(
            "TOO_MANY_ATTEMPTS",
            client.post("/api/auth/login", json={"username": "bob", "password": "bob-pw"}).json()[
                "error"
            ]["code"],
        )
        self.clock.advance(301)
        self.assertEqual(
            200,
            client.post(
                "/api/auth/login", json={"username": "bob", "password": "bob-pw"}
            ).status_code,
        )

    def test_the_failed_sign_in_table_forgets_names_that_stopped_failing(self) -> None:
        client = anonymous(self, self.app)
        for index in range(205):
            client.post("/api/auth/login", json={"username": f"typo{index}", "password": "x"})
        self.assertGreater(len(self.app.state.login_failures), 200)
        self.clock.advance(301)
        client.post("/api/auth/login", json={"username": "typo-last", "password": "x"})
        self.assertEqual(1, len(self.app.state.login_failures))

    def test_people_change_their_own_password(self) -> None:
        bob = signed_in(self, self.app, "bob")
        self.assertEqual(
            403, bob.post("/api/auth/password", json={"current": "wrong", "new": "b2"}).status_code
        )
        self.assertEqual(
            204, bob.post("/api/auth/password", json={"current": "bob-pw", "new": "b2"}).status_code
        )
        self.assertEqual(
            200,
            anonymous(self, self.app)
            .post("/api/auth/login", json={"username": "bob", "password": "b2"})
            .status_code,
        )

    def test_the_server_page_reports_load_disk_and_storage(self) -> None:
        server = self.admin.get("/api/admin/server").json()
        self.assertGreaterEqual(server["cpuCount"], 1)
        self.assertGreater(server["disk"]["totalBytes"], 0)
        self.assertIsInstance(server["storage"], list)
        self.assertEqual([], server["jobs"])

    def test_the_audit_log_keeps_failed_writes_and_skips_presence(self) -> None:
        alice = signed_in(self, self.app, "alice")
        alice.post("/api/presence", json={"view": "map"})
        alice.delete("/api/projects/prj_missing")
        log = self.admin.get("/api/admin/audit?failed=true").json()
        self.assertTrue(any(e["action"] == "delete project" and e["status"] == 404 for e in log))
        everything = self.admin.get("/api/admin/audit").json()
        self.assertFalse(any("presence" in e["action"] for e in everything))
        db = connect(self.root / "app.db")
        self.addCleanup(db.close)
        self.assertGreater(db.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0], 0)


class PresenceTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.app = build_secured_app(Path(directory.name), FakeClock())

    def test_people_report_where_they_are_and_see_each_other(self) -> None:
        alice = signed_in(self, self.app, "alice")
        vera = signed_in(self, self.app, "vera")
        alice.post("/api/presence", json={"view": "map"})
        people = {p["username"]: p for p in vera.get("/api/presence").json()}
        self.assertTrue(people["alice"]["online"])
        self.assertEqual("map", people["alice"]["place"]["view"])
        self.assertFalse(people["bob"]["online"])
        self.assertIsNone(people["bob"]["lastSeenAt"])


if __name__ == "__main__":
    unittest.main()
