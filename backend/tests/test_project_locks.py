from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from auth_fixtures import FakeClock, anonymous, build_secured_app, signed_in
from fastapi import APIRouter, Depends

from app.api.deps import ensure_project_lock, get_clock, require_editor, require_project_lock
from app.db import get_db

LEASE = 600


class ProjectLockTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.root = Path(temporary_directory.name)
        self.clock = FakeClock()
        self.app = build_secured_app(self.root, self.clock)
        self.alice = signed_in(self, self.app, "alice")
        self.bob = signed_in(self, self.app, "bob")
        self.viewer = signed_in(self, self.app, "vera")
        self.project_id = self.alice.post("/api/projects", json={"name": "P"}).json()["id"]
        self.url = f"/api/projects/{self.project_id}"

    def _lock_field(self, client=None) -> dict | None:
        return (client or self.viewer).get(self.url).json()["lock"]

    def test_acquire_returns_holder_and_expiry(self) -> None:
        response = self.alice.post(f"{self.url}/lock")

        self.assertEqual(200, response.status_code)
        self.assertEqual(
            {"heldBy": "alice", "expiresAt": "2026-12-02T10:10:00.000Z"}, response.json()
        )
        self.assertEqual(response.json(), self._lock_field())

    def test_a_second_editor_is_refused_with_the_holder_name(self) -> None:
        self.alice.post(f"{self.url}/lock")

        response = self.bob.post(f"{self.url}/lock")

        self.assertEqual(409, response.status_code)
        error = response.json()["error"]
        self.assertEqual("LOCKED", error["code"])
        self.assertEqual("alice", error["details"]["heldBy"])
        self.assertEqual("2026-12-02T10:10:00.000Z", error["details"]["expiresAt"])
        self.assertEqual("alice", self._lock_field()["heldBy"])

    def test_acquiring_again_as_the_holder_refreshes_the_lease(self) -> None:
        self.alice.post(f"{self.url}/lock")
        self.clock.advance(100)

        response = self.alice.post(f"{self.url}/lock")

        self.assertEqual(200, response.status_code)
        self.assertEqual("2026-12-02T10:11:40.000Z", response.json()["expiresAt"])

    def test_heartbeat_extends_the_lease_from_now(self) -> None:
        self.alice.post(f"{self.url}/lock")
        self.clock.advance(300)

        response = self.alice.post(f"{self.url}/lock/heartbeat")

        self.assertEqual(200, response.status_code)
        self.assertEqual("2026-12-02T10:15:00.000Z", response.json()["expiresAt"])
        self.clock.advance(LEASE - 1)
        self.assertEqual(409, self.bob.post(f"{self.url}/lock").status_code)

    def test_a_heartbeat_keeps_the_lock_beyond_the_original_lease(self) -> None:
        self.alice.post(f"{self.url}/lock")
        for _ in range(5):
            self.clock.advance(300)
            self.assertEqual(200, self.alice.post(f"{self.url}/lock/heartbeat").status_code)

        self.assertEqual("alice", self._lock_field()["heldBy"])

    def test_the_lease_expires_after_ttl_seconds_without_a_heartbeat(self) -> None:
        self.alice.post(f"{self.url}/lock")

        self.clock.advance(LEASE - 1)
        self.assertEqual("alice", self._lock_field()["heldBy"])
        self.clock.advance(1)
        self.assertIsNone(self._lock_field())

    def test_another_editor_takes_over_after_expiry(self) -> None:
        self.alice.post(f"{self.url}/lock")
        self.clock.advance(LEASE)

        response = self.bob.post(f"{self.url}/lock")

        self.assertEqual(200, response.status_code)
        self.assertEqual("bob", response.json()["heldBy"])
        self.assertEqual("bob", self._lock_field()["heldBy"])

    def test_the_old_holder_is_not_the_holder_after_a_takeover(self) -> None:
        self.alice.post(f"{self.url}/lock")
        self.clock.advance(LEASE)
        self.bob.post(f"{self.url}/lock")

        heartbeat = self.alice.post(f"{self.url}/lock/heartbeat")
        release = self.alice.delete(f"{self.url}/lock")
        write = self.alice.patch(self.url, json={"name": "Mine"})

        self.assertEqual(403, heartbeat.status_code)
        self.assertEqual("NOT_LOCK_HOLDER", heartbeat.json()["error"]["code"])
        self.assertEqual("bob", heartbeat.json()["error"]["details"]["heldBy"])
        self.assertEqual(403, release.status_code)
        self.assertEqual(409, write.status_code)
        self.assertEqual("bob", self._lock_field()["heldBy"])

    def test_heartbeat_after_expiry_is_refused_even_if_nobody_took_over(self) -> None:
        self.alice.post(f"{self.url}/lock")
        self.clock.advance(LEASE)

        response = self.alice.post(f"{self.url}/lock/heartbeat")

        self.assertEqual(403, response.status_code)
        self.assertEqual("NOT_LOCK_HOLDER", response.json()["error"]["code"])
        self.assertEqual(200, self.alice.post(f"{self.url}/lock").status_code)

    def test_heartbeat_without_a_lock_is_refused(self) -> None:
        response = self.alice.post(f"{self.url}/lock/heartbeat")

        self.assertEqual(403, response.status_code)
        self.assertEqual("NOT_LOCK_HOLDER", response.json()["error"]["code"])

    def test_release_frees_the_project_for_another_editor(self) -> None:
        self.alice.post(f"{self.url}/lock")

        released = self.alice.delete(f"{self.url}/lock")

        self.assertEqual(204, released.status_code)
        self.assertIsNone(self._lock_field())
        self.assertEqual(200, self.bob.post(f"{self.url}/lock").status_code)

    def test_release_is_idempotent_and_cannot_force_unlock(self) -> None:
        self.assertEqual(204, self.alice.delete(f"{self.url}/lock").status_code)
        self.alice.post(f"{self.url}/lock")

        forced = self.bob.delete(f"{self.url}/lock")

        self.assertEqual(403, forced.status_code)
        self.assertEqual("NOT_LOCK_HOLDER", forced.json()["error"]["code"])
        self.assertEqual("alice", self._lock_field()["heldBy"])

    def test_viewers_are_never_blocked_from_reading(self) -> None:
        self.alice.post(f"{self.url}/lock")

        self.assertEqual(200, self.viewer.get(self.url).status_code)
        self.assertEqual(200, self.viewer.get("/api/projects").status_code)
        self.assertEqual(200, self.viewer.get("/api/pointcloud").status_code)

    def test_a_viewer_cannot_take_the_lock(self) -> None:
        response = self.viewer.post(f"{self.url}/lock")

        self.assertEqual(403, response.status_code)
        self.assertEqual("FORBIDDEN", response.json()["error"]["code"])
        self.assertIsNone(self._lock_field())

    def test_lock_routes_of_an_unknown_project_are_404(self) -> None:
        for method, suffix in (("POST", "lock"), ("POST", "lock/heartbeat"), ("DELETE", "lock")):
            with self.subTest(route=f"{method} {suffix}"):
                response = self.alice.request(method, f"/api/projects/prj_missing/{suffix}")

                self.assertEqual(404, response.status_code)

    def test_the_lease_length_is_a_setting(self) -> None:
        app = build_secured_app(self.root / "short", self.clock, lock_ttl_seconds=30)
        editor = signed_in(self, app, "alice")
        project_id = editor.post("/api/projects", json={"name": "S"}).json()["id"]

        response = editor.post(f"/api/projects/{project_id}/lock")

        self.assertEqual("2026-12-02T10:00:30.000Z", response.json()["expiresAt"])

    def test_the_lock_survives_recreating_the_app(self) -> None:
        self.alice.post(f"{self.url}/lock")

        restarted = build_secured_app(self.root, self.clock)

        self.assertEqual(
            409, signed_in(self, restarted, "bob").post(f"{self.url}/lock").status_code
        )
        self.assertEqual(
            200, signed_in(self, restarted, "alice").post(f"{self.url}/lock").status_code
        )


class RequireProjectLockTest(unittest.TestCase):
    """The dependency other slices put on every write route of a project."""

    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.clock = FakeClock()
        self.app = build_secured_app(Path(temporary_directory.name), self.clock)

        router = APIRouter()

        @router.post(
            "/api/projects/{project_id}/probe", dependencies=[Depends(require_project_lock)]
        )
        def probe(project_id: str) -> dict:
            return {"ok": True}

        @router.post("/api/records/{record_id}/probe")
        def probe_by_record(
            record_id: str,
            user=Depends(require_editor),
            db=Depends(get_db),
            clock=Depends(get_clock),
        ) -> dict:
            ensure_project_lock(db, clock, user, record_id)
            return {"ok": True}

        self.app.include_router(router)
        self.alice = signed_in(self, self.app, "alice")
        self.bob = signed_in(self, self.app, "bob")
        self.viewer = signed_in(self, self.app, "vera")
        self.project_id = self.alice.post("/api/projects", json={"name": "P"}).json()["id"]
        self.probe = f"/api/projects/{self.project_id}/probe"

    def test_without_a_lock_the_write_is_refused_with_no_holder(self) -> None:
        response = self.alice.post(self.probe)

        self.assertEqual(409, response.status_code)
        error = response.json()["error"]
        self.assertEqual("LOCKED", error["code"])
        self.assertEqual({"heldBy": None}, error["details"])

    def test_the_holder_may_write(self) -> None:
        self.alice.post(f"/api/projects/{self.project_id}/lock")

        self.assertEqual(200, self.alice.post(self.probe).status_code)

    def test_another_editor_is_refused_with_the_holder_name(self) -> None:
        self.alice.post(f"/api/projects/{self.project_id}/lock")

        response = self.bob.post(self.probe)

        self.assertEqual(409, response.status_code)
        self.assertEqual("alice", response.json()["error"]["details"]["heldBy"])

    def test_an_expired_lease_no_longer_allows_writes(self) -> None:
        self.alice.post(f"/api/projects/{self.project_id}/lock")
        self.clock.advance(LEASE)

        self.assertEqual(409, self.alice.post(self.probe).status_code)

    def test_a_viewer_is_forbidden_before_the_lock_is_looked_at(self) -> None:
        self.assertEqual(403, self.viewer.post(self.probe).status_code)

    def test_an_unknown_project_is_404(self) -> None:
        response = self.alice.post("/api/projects/prj_missing/probe")

        self.assertEqual(404, response.status_code)

    def test_an_anonymous_caller_is_unauthenticated(self) -> None:
        self.assertEqual(401, anonymous(self, self.app).post(self.probe).status_code)

    def test_ensure_project_lock_serves_routes_keyed_by_another_id(self) -> None:
        url = f"/api/records/{self.project_id}/probe"
        self.assertEqual(409, self.alice.post(url).status_code)

        self.alice.post(f"/api/projects/{self.project_id}/lock")

        self.assertEqual(200, self.alice.post(url).status_code)
        self.assertEqual(409, self.bob.post(url).status_code)
