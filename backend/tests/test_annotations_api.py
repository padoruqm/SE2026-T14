from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from auth_fixtures import FakeClock, anonymous, build_secured_app, signed_in
from pyproj import Transformer
from test_tiles_api import files, las_bytes

from app.db import connect

# A point on the Kiama 2011 tile E302000-304000 N6160000-6162000 (GDA94 / MGA 56).
EAST, NORTH = 303000.0, 6161000.0
DEGREES = 1e-6
METRES = 1e-3


def to_wgs84(crs: str, x: float, y: float) -> tuple[float, float]:
    return Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform(x, y)


def from_wgs84(crs: str, lon: float, lat: float) -> tuple[float, float]:
    return Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform(lon, lat)


class AnnotationsApiTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.root = Path(temporary_directory.name)
        self.clock = FakeClock()
        self.app = build_secured_app(self.root, self.clock)
        self.alice = signed_in(self, self.app, "alice")
        self.bob = signed_in(self, self.app, "bob")
        self.viewer = signed_in(self, self.app, "vera")
        self.project_id = self.new_project("Kiama")
        self.url = f"/api/projects/{self.project_id}"
        tile = self.alice.post(
            f"{self.url}/tiles", files=files("kiama.laz", las_bytes(east=302000, north=6160000))
        )
        self.assertEqual(201, tile.status_code, tile.text)

    def new_project(self, name: str) -> str:
        project_id = self.alice.post("/api/projects", json={"name": name}).json()["id"]
        self.alice.post(f"/api/projects/{project_id}/lock")
        return project_id

    def create(self, client=None, url=None, **body):
        body.setdefault("title", "Blowhole")
        return (client or self.alice).post(f"{url or self.url}/annotations", json=body)

    def created(self, **body) -> dict:
        response = self.create(**body)
        self.assertEqual(201, response.status_code, response.text)
        return response.json()

    def listed(self, url=None) -> list[dict]:
        response = self.viewer.get(f"{url or self.url}/annotations")
        self.assertEqual(200, response.status_code, response.text)
        return response.json()

    def assert_invalid(self, response, location: list[str]) -> None:
        self.assertEqual(422, response.status_code, response.text)
        error = response.json()["error"]
        self.assertEqual("VALIDATION_ERROR", error["code"])
        self.assertIn(
            location, [field["location"][: len(location)] for field in error["details"]["fields"]]
        )

    def test_a_3d_pick_gets_its_lon_lat_from_the_project_crs(self) -> None:
        annotation = self.created(title="  Rock platform  ", x=EAST, y=NORTH, z=4.25)

        lon, lat = to_wgs84("EPSG:28356", EAST, NORTH)
        self.assertEqual(
            {
                "id",
                "projectId",
                "siteId",
                "title",
                "note",
                "lon",
                "lat",
                "x",
                "y",
                "z",
                "crs",
                "attributes",
                "createdBy",
                "createdAt",
                "updatedAt",
                "kind",
                "points",
                "lonlat",
                "measurements",
            },
            set(annotation),
        )
        self.assertTrue(annotation["id"].startswith("ann_"))
        self.assertEqual(self.project_id, annotation["projectId"])
        self.assertEqual("Rock platform", annotation["title"])
        self.assertEqual("", annotation["note"])
        self.assertEqual((EAST, NORTH, 4.25), (annotation["x"], annotation["y"], annotation["z"]))
        self.assertEqual("EPSG:28356", annotation["crs"])
        self.assertAlmostEqual(lon, annotation["lon"], delta=DEGREES)
        self.assertAlmostEqual(lat, annotation["lat"], delta=DEGREES)
        self.assertAlmostEqual(150.86, annotation["lon"], delta=0.02)
        self.assertAlmostEqual(-34.67, annotation["lat"], delta=0.02)
        self.assertEqual({}, annotation["attributes"])
        self.assertIsNone(annotation["siteId"])
        self.assertEqual("alice", annotation["createdBy"])
        self.assertEqual("2026-12-02T10:00:00.000Z", annotation["createdAt"])
        self.assertEqual(annotation["createdAt"], annotation["updatedAt"])
        self.assertEqual("point", annotation["kind"])
        self.assertIsNone(annotation["points"])
        self.assertIsNone(annotation["lonlat"])
        self.assertIsNone(annotation["measurements"])

    def test_a_map_click_gets_its_x_y_in_the_project_crs(self) -> None:
        lon, lat = 150.8641, -34.6716

        annotation = self.created(lon=lon, lat=lat, note="Kiama Blowhole")

        x, y = from_wgs84("EPSG:28356", lon, lat)
        self.assertEqual((lon, lat), (annotation["lon"], annotation["lat"]))
        self.assertAlmostEqual(x, annotation["x"], delta=METRES)
        self.assertAlmostEqual(y, annotation["y"], delta=METRES)
        self.assertIsNone(annotation["z"])
        self.assertEqual("EPSG:28356", annotation["crs"])
        self.assertEqual("Kiama Blowhole", annotation["note"])

    def test_a_given_crs_is_normalized_and_used_instead_of_the_project_crs(self) -> None:
        annotation = self.created(x=EAST, y=NORTH, crs="epsg:7856")

        lon, lat = to_wgs84("EPSG:7856", EAST, NORTH)
        self.assertEqual("EPSG:7856", annotation["crs"])
        self.assertAlmostEqual(lon, annotation["lon"], delta=DEGREES)
        self.assertAlmostEqual(lat, annotation["lat"], delta=DEGREES)

    def test_a_lon_lat_with_a_given_crs_is_converted_to_that_crs(self) -> None:
        annotation = self.created(lon=150.8641, lat=-34.6716, z=2.0, crs="EPSG:7856")

        x, y = from_wgs84("EPSG:7856", 150.8641, -34.6716)
        self.assertAlmostEqual(x, annotation["x"], delta=METRES)
        self.assertAlmostEqual(y, annotation["y"], delta=METRES)
        self.assertEqual(2.0, annotation["z"])

    def test_without_any_crs_a_position_cannot_be_converted(self) -> None:
        bare = f"/api/projects/{self.new_project('Empty')}"

        for body in ({"lon": 150.86, "lat": -34.67}, {"x": EAST, "y": NORTH}):
            with self.subTest(body=body):
                response = self.create(url=bare, **body)
                self.assertEqual(409, response.status_code, response.text)
                self.assertEqual("CRS_REQUIRED", response.json()["error"]["code"])
        self.assertEqual([], self.listed(bare))
        given = self.create(url=bare, x=EAST, y=NORTH, crs="EPSG:28356")
        self.assertEqual(201, given.status_code, given.text)

    def test_invalid_bodies_are_refused_with_the_field(self) -> None:
        cases = [
            ({"title": None, "lon": 150.0, "lat": -34.0}, ["body", "title"]),
            ({"title": "   ", "lon": 150.0, "lat": -34.0}, ["body", "title"]),
            ({"title": "x" * 121, "lon": 150.0, "lat": -34.0}, ["body", "title"]),
            ({"title": "a\u0007b", "lon": 150.0, "lat": -34.0}, ["body", "title"]),
            ({"note": "n" * 2001, "lon": 150.0, "lat": -34.0}, ["body", "note"]),
            ({"lon": 180.5, "lat": -34.0}, ["body", "lon"]),
            ({"lon": 150.0, "lat": -90.5}, ["body", "lat"]),
            ({"lon": 150.0}, ["body", "lat"]),
            ({"y": NORTH}, ["body", "x"]),
            ({}, ["body", "lon"]),
            ({"z": 3.0}, ["body", "lon"]),
            ({"lon": 150.0, "lat": -34.0, "x": EAST, "y": NORTH}, ["body", "x"]),
            ({"x": EAST, "y": NORTH, "crs": "EPSG:999999"}, ["body", "crs"]),
            ({"x": EAST, "y": NORTH, "crs": "EPSG:4978"}, ["body", "crs"]),
            ({"lon": 150.0, "lat": -34.0, "attributes": {"a": {"b": 1}}}, ["body", "attributes"]),
            ({"lon": 150.0, "lat": -34.0, "attributes": {"a": [1]}}, ["body", "attributes"]),
            ({"lon": 150.0, "lat": -34.0, "attributes": {" ": 1}}, ["body", "attributes"]),
            (
                {"lon": 150.0, "lat": -34.0, "attributes": {f"k{i}": i for i in range(33)}},
                ["body", "attributes"],
            ),
            ({"lon": 150.0, "lat": -34.0, "colour": "red"}, ["body", "colour"]),
            ({"lon": "east", "lat": -34.0}, ["body", "lon"]),
        ]
        for body, location in cases:
            with self.subTest(body=str(body)[:80]):
                body.setdefault("title", "T")
                self.assert_invalid(self.alice.post(f"{self.url}/annotations", json=body), location)
        not_a_number = self.alice.post(
            f"{self.url}/annotations",
            content=b'{"title": "T", "x": NaN, "y": 6161000}',
            headers={"Content-Type": "application/json"},
        )
        self.assert_invalid(not_a_number, ["body", "x"])
        self.assertEqual([], self.listed())

    def test_limits_at_the_edge_are_accepted(self) -> None:
        annotation = self.created(
            title="t" * 120,
            note="line one\nline two\t" + "n" * 1980,
            lon=150.0,
            lat=-34.0,
            attributes={f"k{i}": i for i in range(32)},
        )
        self.assertEqual(120, len(annotation["title"]))
        self.assertEqual(32, len(annotation["attributes"]))

    def test_attribute_values_keep_their_types(self) -> None:
        attributes = {"text": "sandstone", "count": 3, "depth": 1.5, "safe": True, "none": None}

        annotation = self.created(lon=150.86, lat=-34.67, attributes=attributes)

        self.assertEqual(attributes, annotation["attributes"])
        self.assertIs(True, self.listed()[0]["attributes"]["safe"])
        self.assertEqual(
            "1", self.created(lon=150.86, lat=-34.67, attributes={"s": "1"})["attributes"]["s"]
        )

    def test_the_list_is_in_creation_order_and_open_to_viewers(self) -> None:
        first = self.created(title="First", lon=150.86, lat=-34.67)
        self.clock.advance(5)
        second = self.created(title="Second", x=EAST, y=NORTH)
        third = self.created(title="Third", x=EAST, y=NORTH)

        listed = self.listed()

        self.assertEqual([first["id"], second["id"], third["id"]], [a["id"] for a in listed])
        self.assertEqual(first, listed[0])
        other = f"/api/projects/{self.new_project('Other')}"
        self.assertEqual([], self.listed(other))
        self.assertEqual(404, self.viewer.get("/api/projects/prj_x/annotations").status_code)

    def test_patch_changes_text_and_attributes(self) -> None:
        annotation = self.created(lon=150.86, lat=-34.67, note="old", attributes={"a": 1})
        self.clock.advance(60)

        response = self.alice.patch(
            f"/api/annotations/{annotation['id']}",
            json={"title": " Renamed ", "attributes": {"b": "two"}},
        )

        self.assertEqual(200, response.status_code, response.text)
        updated = response.json()
        self.assertEqual("Renamed", updated["title"])
        self.assertEqual("old", updated["note"])
        self.assertEqual({"b": "two"}, updated["attributes"])
        self.assertEqual(
            [annotation[k] for k in ("lon", "lat", "x", "y", "z")],
            [updated[k] for k in ("lon", "lat", "x", "y", "z")],
        )
        self.assertEqual(annotation["createdAt"], updated["createdAt"])
        self.assertEqual("2026-12-02T10:01:00.000Z", updated["updatedAt"])
        cleared = self.alice.patch(
            f"/api/annotations/{annotation['id']}", json={"note": None, "attributes": None}
        ).json()
        self.assertEqual(("", {}), (cleared["note"], cleared["attributes"]))
        self.assertEqual(cleared, self.listed()[0])

    def test_moving_by_lon_lat_recomputes_x_y(self) -> None:
        annotation = self.created(x=EAST, y=NORTH, z=7.0)

        moved = self.alice.patch(
            f"/api/annotations/{annotation['id']}", json={"lon": 150.8641, "lat": -34.6716}
        ).json()

        x, y = from_wgs84("EPSG:28356", 150.8641, -34.6716)
        self.assertAlmostEqual(x, moved["x"], delta=METRES)
        self.assertAlmostEqual(y, moved["y"], delta=METRES)
        self.assertEqual((150.8641, -34.6716), (moved["lon"], moved["lat"]))
        self.assertIsNone(moved["z"], "a map move drops the height of the old spot")

    def test_moving_by_x_y_recomputes_lon_lat_in_the_annotation_crs(self) -> None:
        annotation = self.created(lon=150.86, lat=-34.67, crs="EPSG:7856")

        moved = self.alice.patch(
            f"/api/annotations/{annotation['id']}", json={"x": EAST, "y": NORTH, "z": 1.5}
        ).json()

        lon, lat = to_wgs84("EPSG:7856", EAST, NORTH)
        self.assertEqual(
            (EAST, NORTH, 1.5, "EPSG:7856"), (moved["x"], moved["y"], moved["z"], moved["crs"])
        )
        self.assertAlmostEqual(lon, moved["lon"], delta=DEGREES)
        self.assertAlmostEqual(lat, moved["lat"], delta=DEGREES)

    def test_z_alone_changes_only_the_height(self) -> None:
        annotation = self.created(x=EAST, y=NORTH, z=7.0)
        url = f"/api/annotations/{annotation['id']}"

        raised = self.alice.patch(url, json={"z": 9.5}).json()
        self.assertEqual(9.5, raised["z"])
        self.assertEqual((annotation["lon"], annotation["lat"]), (raised["lon"], raised["lat"]))
        self.assertIsNone(self.alice.patch(url, json={"z": None}).json()["z"])

    def test_invalid_patches_are_refused(self) -> None:
        url = f"/api/annotations/{self.created(lon=150.86, lat=-34.67)['id']}"
        cases = [
            ({"title": None}, ["body", "title"]),
            ({"title": ""}, ["body", "title"]),
            ({"lon": 150.0}, ["body", "lat"]),
            ({"lon": 150.0, "lat": -34.0, "x": 1.0, "y": 2.0}, ["body", "x"]),
            ({"crs": "EPSG:7856"}, ["body", "crs"]),
            ({"siteId": "site_1"}, ["body", "siteId"]),
            ({"attributes": {f"k{i}": i for i in range(33)}}, ["body", "attributes"]),
        ]
        for body, location in cases:
            with self.subTest(body=str(body)[:80]):
                self.assert_invalid(self.alice.patch(url, json=body), location)

    def test_delete_removes_the_annotation(self) -> None:
        keep = self.created(title="Keep", lon=150.86, lat=-34.67)
        gone = self.created(title="Gone", lon=150.86, lat=-34.67)

        response = self.alice.delete(f"/api/annotations/{gone['id']}")

        self.assertEqual(204, response.status_code)
        self.assertEqual([keep["id"]], [a["id"] for a in self.listed()])
        self.assertEqual(404, self.alice.delete(f"/api/annotations/{gone['id']}").status_code)
        self.assertEqual(
            404, self.alice.patch(f"/api/annotations/{gone['id']}", json={}).status_code
        )

    def test_viewers_read_but_never_write(self) -> None:
        annotation = self.created(lon=150.86, lat=-34.67)
        url = f"/api/annotations/{annotation['id']}"

        writes = [
            self.create(client=self.viewer, lon=150.86, lat=-34.67),
            self.viewer.patch(url, json={"title": "No"}),
            self.viewer.delete(url),
        ]

        for response in writes:
            self.assertEqual(403, response.status_code, response.text)
            self.assertEqual("FORBIDDEN", response.json()["error"]["code"])
        self.assertEqual([annotation], self.listed())
        for export_format in ("kml", "csv"):
            exported = self.viewer.get(f"{self.url}/annotations/export?format={export_format}")
            self.assertEqual(200, exported.status_code)

    def test_writes_need_the_project_lock(self) -> None:
        annotation = self.created(lon=150.86, lat=-34.67)
        url = f"/api/annotations/{annotation['id']}"

        refused = [
            self.create(client=self.bob, lon=150.86, lat=-34.67),
            self.bob.patch(url, json={"title": "No"}),
            self.bob.delete(url),
        ]

        for response in refused:
            self.assertEqual(409, response.status_code, response.text)
            self.assertEqual("LOCKED", response.json()["error"]["code"])
            self.assertEqual("alice", response.json()["error"]["details"]["heldBy"])
        self.alice.delete(f"{self.url}/lock")
        released = self.create(lon=150.86, lat=-34.67)
        self.assertEqual(409, released.status_code)
        self.assertIsNone(released.json()["error"]["details"]["heldBy"])
        self.assertEqual([annotation], self.listed())

    def test_the_lock_of_the_annotations_own_project_is_checked(self) -> None:
        annotation = self.created(lon=150.86, lat=-34.67)
        other = self.bob.post("/api/projects", json={"name": "Bob's"}).json()["id"]
        self.bob.post(f"/api/projects/{other}/lock")

        response = self.bob.patch(f"/api/annotations/{annotation['id']}", json={"title": "Mine"})

        self.assertEqual(409, response.status_code)

    def test_a_session_is_required(self) -> None:
        stranger = anonymous(self, self.app)
        self.assertEqual(401, stranger.get(f"{self.url}/annotations").status_code)
        self.assertEqual(401, stranger.get(f"{self.url}/annotations/export?format=kml").status_code)
        self.assertEqual(401, stranger.delete("/api/annotations/ann_x").status_code)

    def test_deleting_the_project_deletes_its_annotations(self) -> None:
        other = f"/api/projects/{self.new_project('Other')}"
        self.created(lon=150.86, lat=-34.67)
        self.created(lon=150.86, lat=-34.67)
        kept = self.create(url=other, x=EAST, y=NORTH, crs="EPSG:28356").json()

        self.assertEqual(204, self.alice.delete(self.url).status_code)

        db = connect(self.root / "app.db")
        self.addCleanup(db.close)
        rows = db.execute("SELECT id FROM annotations").fetchall()
        self.assertEqual([kept["id"]], [row["id"] for row in rows])
        self.assertEqual(404, self.viewer.get(f"{self.url}/annotations").status_code)


if __name__ == "__main__":
    unittest.main()
