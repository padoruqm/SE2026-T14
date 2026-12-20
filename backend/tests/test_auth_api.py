from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from auth_fixtures import FakeClock, anonymous, build_secured_app, signed_in

from app.core.config import Settings
from app.db import connect
from app.main import create_app


class AuthApiTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.root = Path(temporary_directory.name)
        self.clock = FakeClock()
        self.app = build_secured_app(self.root, self.clock)
        self.client = anonymous(self, self.app)

    def test_login_returns_the_user_and_sets_the_cookie(self) -> None:
        response = self.client.post(
            "/api/auth/login", json={"username": "alice", "password": "alice-pw"}
        )

        self.assertEqual(200, response.status_code)
        user = response.json()["user"]
        self.assertEqual({"id", "username", "role", "impersonator"}, set(user))
        self.assertIsNone(user["impersonator"])
        self.assertEqual(("alice", "editor"), (user["username"], user["role"]))
        self.assertTrue(user["id"].startswith("usr_"))

    def test_the_cookie_is_http_only_lax_and_lasts_twelve_hours(self) -> None:
        response = self.client.post(
            "/api/auth/login", json={"username": "vera", "password": "vera-pw"}
        )

        header = response.headers["set-cookie"]
        self.assertTrue(header.startswith("pce_session="))
        self.assertIn("HttpOnly", header)
        self.assertIn("SameSite=lax", header)
        self.assertIn("Path=/", header)
        self.assertIn("Max-Age=43200", header)

    def test_only_a_hash_of_the_token_is_stored(self) -> None:
        self.client.post("/api/auth/login", json={"username": "alice", "password": "alice-pw"})
        token = self.client.cookies["pce_session"]

        db = connect(self.root / "app.db")
        self.addCleanup(db.close)
        rows = db.execute("SELECT token_hash FROM sessions").fetchall()
        self.assertEqual(1, len(rows))
        self.assertNotEqual(token, rows[0]["token_hash"])
        self.assertEqual(64, len(rows[0]["token_hash"]))

    def test_passwords_are_stored_hashed(self) -> None:
        db = connect(self.root / "app.db")
        self.addCleanup(db.close)
        hashes = [r[0] for r in db.execute("SELECT password_hash FROM users")]

        # The three seeded accounts and the first admin, made on the first start.
        self.assertEqual(4, len(hashes))
        for stored in hashes:
            self.assertTrue(stored.startswith("$argon2"))
            self.assertNotIn("-pw", stored)

    def test_a_wrong_password_and_an_unknown_user_are_the_same_error(self) -> None:
        for body in (
            {"username": "alice", "password": "nope"},
            {"username": "nobody", "password": "alice-pw"},
        ):
            response = self.client.post("/api/auth/login", json=body)

            self.assertEqual(401, response.status_code)
            self.assertEqual("INVALID_CREDENTIALS", response.json()["error"]["code"])
            self.assertNotIn("set-cookie", response.headers)

    def test_login_rejects_a_malformed_body(self) -> None:
        response = self.client.post("/api/auth/login", json={"username": "alice"})

        self.assertEqual(422, response.status_code)
        self.assertEqual("VALIDATION_ERROR", response.json()["error"]["code"])

    def test_me_returns_the_signed_in_user(self) -> None:
        client = signed_in(self, self.app, "bob")

        response = client.get("/api/auth/me")

        self.assertEqual(200, response.status_code)
        self.assertEqual("bob", response.json()["user"]["username"])

    def test_me_without_a_session_is_unauthenticated(self) -> None:
        response = self.client.get("/api/auth/me")

        self.assertEqual(401, response.status_code)
        body = response.json()["error"]
        self.assertEqual("UNAUTHENTICATED", body["code"])
        self.assertEqual({"code", "message", "requestId", "details"}, set(body))

    def test_a_forged_cookie_is_unauthenticated(self) -> None:
        self.client.cookies.set("pce_session", "not-a-real-token")

        self.assertEqual(401, self.client.get("/api/auth/me").status_code)

    def test_logout_ends_the_session_and_clears_the_cookie(self) -> None:
        client = signed_in(self, self.app, "alice")

        response = client.post("/api/auth/logout")

        self.assertEqual(204, response.status_code)
        self.assertIn("pce_session=", response.headers["set-cookie"])
        self.assertIn("Max-Age=0", response.headers["set-cookie"])
        self.assertEqual(401, client.get("/api/auth/me").status_code)

    def test_a_logged_out_token_stays_invalid_when_replayed(self) -> None:
        client = signed_in(self, self.app, "alice")
        token = client.cookies["pce_session"]
        client.post("/api/auth/logout")

        replay = anonymous(self, self.app)
        replay.cookies.set("pce_session", token)

        self.assertEqual(401, replay.get("/api/auth/me").status_code)

    def test_a_session_expires_after_the_ttl(self) -> None:
        client = signed_in(self, self.app, "alice")

        self.clock.advance(43200 - 1)
        self.assertEqual(200, client.get("/api/auth/me").status_code)
        self.clock.advance(2)
        self.assertEqual(401, client.get("/api/auth/me").status_code)

    def test_the_session_ttl_is_configurable(self) -> None:
        app = build_secured_app(self.root / "other", self.clock, session_ttl_seconds=60)
        client = signed_in(self, app, "alice")

        self.clock.advance(61)

        self.assertEqual(401, client.get("/api/auth/me").status_code)

    def test_two_sessions_of_one_user_are_independent(self) -> None:
        first = signed_in(self, self.app, "alice")
        second = signed_in(self, self.app, "alice")

        first.post("/api/auth/logout")

        self.assertEqual(401, first.get("/api/auth/me").status_code)
        self.assertEqual(200, second.get("/api/auth/me").status_code)

    def test_limits_report_the_upload_limit(self) -> None:
        client = signed_in(self, self.app, "vera")

        response = client.get("/api/limits")

        self.assertEqual(200, response.status_code)
        self.assertEqual(1024 * 1024, response.json()["maxUploadBytes"])

    def test_limits_need_a_session(self) -> None:
        self.assertEqual(401, self.client.get("/api/limits").status_code)

    def test_health_and_login_are_open(self) -> None:
        self.assertEqual(200, self.client.get("/health").status_code)
        self.assertEqual(422, self.client.post("/api/auth/login", json={}).status_code)


class AuthDisabledTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.settings = Settings(storage_root=Path(temporary_directory.name), max_upload_bytes=1024)
        self.client = anonymous(self, create_app(self.settings))

    def test_every_request_is_the_editor_dev(self) -> None:
        response = self.client.get("/api/auth/me")

        self.assertEqual(200, response.status_code)
        user = response.json()["user"]
        self.assertEqual(("dev", "editor"), (user["username"], user["role"]))

    def test_the_dev_account_cannot_log_in(self) -> None:
        response = self.client.post("/api/auth/login", json={"username": "dev", "password": "!"})

        self.assertEqual(401, response.status_code)

    def test_protected_routes_are_open(self) -> None:
        self.assertEqual(200, self.client.get("/api/projects").status_code)
        self.assertEqual(204, self.client.post("/api/auth/logout").status_code)


class SeededUsersTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.root = Path(temporary_directory.name)

    def _users(self) -> dict[str, str]:
        db = connect(self.root / "app.db")
        try:
            return {r["username"]: r["role"] for r in db.execute("SELECT * FROM users")}
        finally:
            db.close()

    def test_users_are_seeded_with_their_roles(self) -> None:
        build_secured_app(self.root)

        self.assertEqual(
            {"alice": "editor", "bob": "editor", "vera": "viewer", "admin": "editor"},
            self._users(),
        )

    def test_restarting_does_not_duplicate_or_reset_users(self) -> None:
        build_secured_app(self.root)
        db = connect(self.root / "app.db")
        before = db.execute("SELECT id, password_hash FROM users WHERE username='alice'").fetchone()
        db.close()

        build_secured_app(self.root)

        db = connect(self.root / "app.db")
        self.addCleanup(db.close)
        after = db.execute("SELECT id, password_hash FROM users WHERE username='alice'").fetchone()
        self.assertEqual(tuple(before), tuple(after))
        self.assertEqual(4, db.execute("SELECT COUNT(*) FROM users").fetchone()[0])

    def test_a_new_user_is_added_on_the_next_start(self) -> None:
        build_secured_app(self.root)

        from app.core.config import parse_users

        create_app(
            Settings(
                storage_root=self.root,
                max_upload_bytes=1024,
                auth_disabled=False,
                users=parse_users("carol:viewer:carol-pw"),
            )
        )

        self.assertIn("carol", self._users())
        self.assertIn("alice", self._users())

    def test_a_session_survives_recreating_the_app(self) -> None:
        clock = FakeClock()
        client = signed_in(self, build_secured_app(self.root, clock), "alice")
        token = client.cookies["pce_session"]

        restarted = anonymous(self, build_secured_app(self.root, clock))
        restarted.cookies.set("pce_session", token)

        self.assertEqual(200, restarted.get("/api/auth/me").status_code)
