from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from auth_fixtures import FakeClock, anonymous, build_secured_app, signed_in
from fastapi.testclient import TestClient
from las_fixtures import build_las

CROP = {"bounds": {"minX": 0, "minY": 0, "minZ": 0, "maxX": 1, "maxY": 1, "maxZ": 1}}


def _upload(client: TestClient):
    return client.post("/api/upload", files={"file": ("a.las", build_las())})


# (method, path, request kwargs) for the routes that only editors may call.
WRITE_ROUTES = [
    ("POST", "/api/upload", {"files": {"file": ("a.las", b"x")}}),
    ("DELETE", "/api/pointcloud/pc_x", {}),
    ("POST", "/api/pointcloud/pc_x/convert", {}),
    ("POST", "/api/pointcloud/pc_x/crop", {"json": CROP}),
    ("POST", "/api/projects", {"json": {"name": "P"}}),
    ("PATCH", "/api/projects/prj_x", {"json": {"name": "Q"}}),
    ("DELETE", "/api/projects/prj_x", {}),
    ("POST", "/api/projects/prj_x/lock", {}),
    ("POST", "/api/projects/prj_x/lock/heartbeat", {}),
    ("DELETE", "/api/projects/prj_x/lock", {}),
]

READ_ROUTES = [
    ("GET", "/api/limits", {}),
    ("GET", "/api/auth/me", {}),
    ("GET", "/api/pointcloud", {}),
    ("GET", "/api/pointcloud/pc_x", {}),
    ("GET", "/api/pointcloud/pc_x/download", {}),
    ("GET", "/api/pointcloud/pc_x/viewer/metadata.json", {}),
    ("GET", "/api/job/job_x", {}),
    ("GET", "/api/projects", {}),
    ("GET", "/api/projects/prj_x", {}),
    ("POST", "/api/auth/logout", {}),
]


class AccessControlTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.app = build_secured_app(Path(temporary_directory.name), FakeClock())

    def test_no_route_but_health_and_login_works_without_a_session(self) -> None:
        guest = anonymous(self, self.app)

        for method, path, kwargs in WRITE_ROUTES + READ_ROUTES:
            with self.subTest(route=f"{method} {path}"):
                response = guest.request(method, path, **kwargs)

                self.assertEqual(401, response.status_code)
                self.assertEqual("UNAUTHENTICATED", response.json()["error"]["code"])

    def test_a_viewer_cannot_call_any_write_route(self) -> None:
        viewer = signed_in(self, self.app, "vera")

        for method, path, kwargs in WRITE_ROUTES:
            with self.subTest(route=f"{method} {path}"):
                response = viewer.request(method, path, **kwargs)

                self.assertEqual(403, response.status_code)
                self.assertEqual("FORBIDDEN", response.json()["error"]["code"])

    def test_a_viewer_can_still_read(self) -> None:
        viewer = signed_in(self, self.app, "vera")

        for method, path, kwargs in READ_ROUTES:
            with self.subTest(route=f"{method} {path}"):
                response = viewer.request(method, path, **kwargs)

                self.assertNotIn(response.status_code, (401, 403))

    def test_a_viewer_cannot_upload_a_valid_file(self) -> None:
        response = _upload(signed_in(self, self.app, "vera"))

        self.assertEqual(403, response.status_code)
        self.assertEqual([], signed_in(self, self.app, "alice").get("/api/pointcloud").json())

    def test_an_editor_can_upload_and_a_viewer_then_lists_it(self) -> None:
        editor = signed_in(self, self.app, "alice")

        uploaded = _upload(editor)
        listing = signed_in(self, self.app, "vera").get("/api/pointcloud")

        self.assertEqual(201, uploaded.status_code)
        self.assertEqual([uploaded.json()["id"]], [p["id"] for p in listing.json()])

    def test_an_expired_session_loses_access_to_the_viewer_files(self) -> None:
        clock = FakeClock()
        with tempfile.TemporaryDirectory() as root:
            app = build_secured_app(Path(root), clock)
            client = signed_in(self, app, "vera")
            self.assertEqual(200, client.get("/api/pointcloud").status_code)

            clock.advance(43201)

            response = client.get("/api/pointcloud/pc_x/viewer/metadata.json")
            self.assertEqual(401, response.status_code)
