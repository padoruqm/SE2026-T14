from __future__ import annotations

import csv
import io
import math
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from auth_fixtures import FakeClock, build_secured_app, signed_in
from pyproj import Transformer
from test_tiles_api import files, las_bytes

from app.services import annotation_geometry as geometry
from app.services.annotation_geometry import GeometryError

NS = {"k": "http://www.opengis.net/kml/2.2"}
# A right triangle in GDA94 / MGA 56 on the Kiama tile: legs 30 m (east) and
# 40 m (north), the second leg rising 30 m, so its slope length is 50 m.
A = [303000.0, 6161000.0, 2.0]
B = [303030.0, 6161000.0, 2.0]
C = [303030.0, 6161040.0, 32.0]


def to_wgs84(x: float, y: float) -> tuple[float, float]:
    return Transformer.from_crs("EPSG:28356", "EPSG:4326", always_xy=True).transform(x, y)


class GeometryMathTest(unittest.TestCase):
    def test_a_line_has_exact_segment_lengths_slopes_and_totals(self) -> None:
        vertices = geometry.check_shape("line", geometry.parse_vertices([A, B, C], True))

        m = geometry.measurements("line", vertices, "m")

        self.assertEqual("m", m["unit"])
        self.assertEqual(3, m["vertexCount"])
        self.assertEqual(70.0, m["length2d"])
        self.assertEqual(80.0, m["length3d"])
        self.assertEqual(30.0, m["heightDiff"])
        first, second = m["segments"]
        self.assertEqual(
            {"length2d": 30.0, "length3d": 30.0, "dz": 0.0, "slopeDeg": 0.0, "slopePercent": 0.0},
            first,
        )
        self.assertEqual(40.0, second["length2d"])
        self.assertEqual(50.0, second["length3d"])
        self.assertEqual(30.0, second["dz"])
        self.assertEqual(75.0, second["slopePercent"])
        self.assertEqual(round(math.degrees(math.atan2(3, 4)), 4), second["slopeDeg"])

    def test_a_polygon_has_its_horizontal_area_and_perimeter(self) -> None:
        vertices = geometry.check_shape("polygon", geometry.parse_vertices([A, B, C, A], True))

        m = geometry.measurements("polygon", vertices, "m")

        self.assertEqual(3, len(vertices))  # the closing vertex is dropped
        self.assertEqual(600.0, m["area"])
        self.assertEqual(120.0, m["perimeter"])
        self.assertEqual(round(30 + 50 + math.dist(C, A), 4), m["perimeter3d"])
        self.assertIsNone(m.get("length2d"))

    def test_clockwise_and_counter_clockwise_give_the_same_area(self) -> None:
        ring = geometry.parse_vertices([A, C, B], True)
        self.assertEqual(600.0, geometry.measurements("polygon", ring, "m")["area"])

    def test_without_z_the_3d_values_are_null(self) -> None:
        vertices = geometry.parse_vertices([A[:2], B[:2], [*C[:2], None]], True)

        m = geometry.measurements("line", vertices, "m")

        self.assertEqual(70.0, m["length2d"])
        self.assertIsNone(m["length3d"])
        self.assertIsNone(m["heightDiff"])
        self.assertIsNone(m["segments"][0]["slopeDeg"])

    def test_bad_shapes_are_refused(self) -> None:
        cases = {
            "one vertex line": ("line", [A]),
            "repeated vertex line": ("line", [A, A]),
            "two vertex polygon": ("polygon", [A, B]),
            "flat polygon": ("polygon", [A, B, [303060.0, 6161000.0, 0]]),
            "bow tie": ("polygon", [A, C, B, [303000.0, 6161040.0, 0]]),
            "too many": ("line", [[303000.0 + i, 6161000.0] for i in range(1001)]),
        }
        for name, (kind, values) in cases.items():
            with self.subTest(name), self.assertRaises(GeometryError):
                geometry.check_shape(kind, geometry.parse_vertices(values, True))
        for bad in ([[1.0]], [[1.0, 2.0, 3.0, 4.0]], [[True, 1.0]], [[float("inf"), 1.0]]):
            with self.subTest(bad=bad), self.assertRaises(GeometryError):
                geometry.parse_vertices(bad, True)

    def test_wkt_closes_polygons_and_keeps_z_only_when_complete(self) -> None:
        line = geometry.parse_vertices([A, B], True)
        flat = geometry.parse_vertices([A[:2], B[:2], C[:2]], True)

        self.assertEqual(
            "LINESTRING Z (303000.0 6161000.0 2.0, 303030.0 6161000.0 2.0)",
            geometry.wkt("line", line),
        )
        self.assertEqual(
            "POLYGON ((303000.0 6161000.0, 303030.0 6161000.0, 303030.0 6161040.0, "
            "303000.0 6161000.0))",
            geometry.wkt("polygon", flat),
        )
        self.assertEqual("POINT (1.0 2.0)", geometry.wkt("point", [(1.0, 2.0, None)]))


class MeasurementAnnotationsApiTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.app = build_secured_app(Path(temporary_directory.name), FakeClock())
        self.alice = signed_in(self, self.app, "alice")
        self.viewer = signed_in(self, self.app, "vera")
        self.project_id = self.alice.post("/api/projects", json={"name": "Kiama 2011"}).json()["id"]
        self.url = f"/api/projects/{self.project_id}"
        self.alice.post(f"{self.url}/lock")
        tile = self.alice.post(
            f"{self.url}/tiles", files=files("kiama.laz", las_bytes(east=302000, north=6160000))
        )
        self.assertEqual(201, tile.status_code, tile.text)

    def create(self, **body):
        body.setdefault("title", "Harbour wall")
        return self.alice.post(f"{self.url}/annotations", json=body)

    def created(self, **body) -> dict:
        response = self.create(**body)
        self.assertEqual(201, response.status_code, response.text)
        return response.json()

    def assert_invalid(self, response, location: list[str]) -> None:
        self.assertEqual(422, response.status_code, response.text)
        fields = response.json()["error"]["details"]["fields"]
        self.assertIn(location, [field["location"][: len(location)] for field in fields])

    def test_a_3d_line_stores_vertices_lon_lat_and_measurements(self) -> None:
        line = self.created(kind="line", points=[A, B, C], crs="EPSG:28356")

        self.assertEqual("line", line["kind"])
        self.assertEqual([A, B, C], line["points"])
        for (lon, lat), (x, y, _) in zip(line["lonlat"], [A, B, C]):
            expected = to_wgs84(x, y)
            self.assertAlmostEqual(expected[0], lon, delta=1e-9)
            self.assertAlmostEqual(expected[1], lat, delta=1e-9)
        # The first vertex stands for the line in x/y/z/lon/lat.
        self.assertEqual((A[0], A[1], A[2]), (line["x"], line["y"], line["z"]))
        self.assertEqual(line["lonlat"][0], [line["lon"], line["lat"]])
        m = line["measurements"]
        self.assertEqual(
            (70.0, 80.0, 30.0, "m"), (m["length2d"], m["length3d"], m["heightDiff"], m["unit"])
        )
        self.assertEqual([30.0, 40.0], [s["length2d"] for s in m["segments"]])
        self.assertIsNone(m["area"])
        self.assertEqual(line, self.viewer.get(f"{self.url}/annotations").json()[0])

    def test_a_polygon_drawn_on_the_map_is_measured_in_the_project_crs(self) -> None:
        lonlat = [list(to_wgs84(x, y)) for x, y, _ in (A, B, C)]

        polygon = self.created(kind="polygon", lonlat=lonlat)

        self.assertEqual("EPSG:28356", polygon["crs"])
        self.assertEqual(lonlat, polygon["lonlat"])
        for got, expected in zip(polygon["points"], (A, B, C)):
            self.assertAlmostEqual(expected[0], got[0], delta=1e-6)
            self.assertAlmostEqual(expected[1], got[1], delta=1e-6)
            self.assertIsNone(got[2])
        m = polygon["measurements"]
        self.assertAlmostEqual(600.0, m["area"], delta=1e-3)
        self.assertAlmostEqual(120.0, m["perimeter"], delta=1e-3)
        self.assertIsNone(m["perimeter3d"])
        self.assertIsNone(polygon["z"])

    def test_invalid_geometry_is_refused_with_its_location(self) -> None:
        self.assert_invalid(self.create(kind="line", points=[A]), ["body", "points"])
        self.assert_invalid(
            self.create(kind="polygon", points=[A, C, B, [303000.0, 6161040.0, 0]]),
            ["body", "points"],
        )
        self.assert_invalid(self.create(kind="line", points=[A, B], x=1.0, y=2.0), ["body", "x"])
        self.assert_invalid(self.create(kind="line"), ["body", "points"])
        self.assert_invalid(
            self.create(kind="line", points=[A, B], lonlat=[[150.8, -34.6], [150.9, -34.6]]),
            ["body", "points"],
        )
        self.assert_invalid(
            self.create(kind="line", lonlat=[[150.8, -34.6], [190, -34.6]]), ["body", "lonlat"]
        )
        self.assert_invalid(self.create(x=1.0, y=2.0, points=[A, B]), ["body", "points"])
        self.assert_invalid(self.create(kind="circle", points=[A, B]), ["body", "kind"])
        self.assert_invalid(
            self.create(kind="line", points=[[1.0, 2.0, 3.0, 4.0], A]), ["body", "points"]
        )
        self.assert_invalid(
            self.create(kind="line", points=[[303000.0 + i, 6161000.0] for i in range(1002)]),
            ["body", "points"],
        )

    def test_a_geographic_crs_cannot_measure(self) -> None:
        response = self.create(
            kind="line", points=[[150.8, -34.6], [150.9, -34.6]], crs="EPSG:4326"
        )

        self.assert_invalid(response, ["body", "crs"])
        self.assertEqual(201, self.create(x=150.8, y=-34.6, crs="EPSG:4326").status_code)

    def test_patch_replaces_vertices_and_recomputes(self) -> None:
        line = self.created(kind="line", points=[A, B])

        moved = self.alice.patch(f"/api/annotations/{line['id']}", json={"points": [A, B, C]})
        self.assertEqual(200, moved.status_code, moved.text)
        self.assertEqual(80.0, moved.json()["measurements"]["length3d"])
        as_polygon = self.alice.patch(
            f"/api/annotations/{line['id']}", json={"kind": "polygon", "points": [A, B, C]}
        ).json()
        self.assertEqual(
            ("polygon", 600.0), (as_polygon["kind"], as_polygon["measurements"]["area"])
        )
        retitled = self.alice.patch(f"/api/annotations/{line['id']}", json={"title": "Ramp"}).json()
        self.assertEqual(as_polygon["points"], retitled["points"])
        self.assertEqual(as_polygon["measurements"], retitled["measurements"])
        self.assert_invalid(
            self.alice.patch(f"/api/annotations/{line['id']}", json={"kind": "line"}),
            ["body", "kind"],
        )
        self.assert_invalid(
            self.alice.patch(f"/api/annotations/{line['id']}", json={"z": 3.0}), ["body", "z"]
        )
        point = self.alice.patch(
            f"/api/annotations/{line['id']}", json={"kind": "point", "x": A[0], "y": A[1]}
        ).json()
        self.assertEqual(
            ("point", None, None, None),
            (point["kind"], point["points"], point["lonlat"], point["measurements"]),
        )

    def test_viewers_cannot_save_measurements(self) -> None:
        response = self.viewer.post(
            f"{self.url}/annotations", json={"title": "x", "kind": "line", "points": [A, B]}
        )
        self.assertEqual(403, response.status_code)

    def test_kml_has_a_line_string_and_a_closed_counter_clockwise_polygon(self) -> None:
        self.created(title="Point", x=A[0], y=A[1])
        line = self.created(title="Wall", kind="line", points=[A, B, C])
        # Clockwise on purpose: the export turns it.
        polygon = self.created(title="Ramp", kind="polygon", points=[A, C, B])

        response = self.viewer.get(f"{self.url}/annotations/export", params={"format": "kml"})
        root = ET.fromstring(response.content)
        placemarks = {
            p.findtext("k:name", namespaces=NS): p
            for p in root.findall("k:Document/k:Placemark", NS)
        }

        self.assertIsNotNone(placemarks["Point"].find("k:Point", NS))
        string = placemarks["Wall"].find("k:LineString", NS)
        # Every vertex has a height: drawn at those heights, not draped.
        self.assertIsNone(string.findtext("k:tessellate", namespaces=NS))
        self.assertEqual("absolute", string.findtext("k:altitudeMode", namespaces=NS))
        coordinates = [
            c.split(",") for c in string.findtext("k:coordinates", namespaces=NS).split()
        ]
        self.assertEqual(3, len(coordinates))
        for (lon, lat, height), expected, vertex in zip(
            coordinates, line["lonlat"], (A, B, C), strict=True
        ):
            self.assertAlmostEqual(expected[0], float(lon), delta=1e-8)
            self.assertAlmostEqual(expected[1], float(lat), delta=1e-8)
            self.assertEqual(vertex[2], float(height))
        self.assertGreater(float(coordinates[0][0]), 150)  # lon first
        ring_text = placemarks["Ramp"].findtext(
            "k:Polygon/k:outerBoundaryIs/k:LinearRing/k:coordinates", namespaces=NS
        )
        ring = [tuple(map(float, c.split(",")[:2])) for c in ring_text.split()]
        # Turned counter-clockwise, each height stays with its vertex: C (32 m) is the
        # only corner up the ramp.
        heights = [float(c.split(",")[2]) for c in ring_text.split()]
        top = max(range(3), key=lambda i: ring[i][1])
        self.assertEqual(32.0, heights[top])
        self.assertEqual([2.0, 2.0], sorted(heights[i] for i in range(3) if i != top))
        self.assertEqual(4, len(ring))
        self.assertEqual(ring[0], ring[-1])
        area = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:]))
        self.assertGreater(area, 0)  # counter-clockwise in lon/lat
        self.assertEqual(
            "#measure-polygon", placemarks["Ramp"].findtext("k:styleUrl", namespaces=NS)
        )
        wall = placemarks["Wall"].findtext("k:description", namespaces=NS)
        self.assertIn("Length (horizontal)</th><td>70.00 m", wall)
        self.assertIn("Length (3D)</th><td>80.00 m", wall)
        self.assertIn("Height difference</th><td>+30.00 m", wall)
        self.assertIn("Segment 2</th><td>40.00 m, Δz +30.00 m, slope 36.9°", wall)
        ramp = placemarks["Ramp"].findtext("k:description", namespaces=NS)
        self.assertIn("Area (horizontal)</th><td>600.00 m²", ramp)
        self.assertIn("Perimeter (horizontal)</th><td>120.00 m", ramp)
        data = {
            d.get("name"): d.findtext("k:value", namespaces=NS)
            for d in placemarks["Ramp"].findall("k:ExtendedData/k:Data", NS)
        }
        self.assertEqual(
            ("polygon", "600.0", "120.0", "m"),
            (data["kind"], data["area"], data["perimeter"], data["unit"]),
        )
        self.assertEqual(polygon["id"], data["id"])

    def test_csv_has_kind_measurements_and_wkt(self) -> None:
        self.created(title="Point", x=A[0], y=A[1], z=2.0)
        self.created(title="Wall", kind="line", points=[A, B, C])
        self.created(title="Ramp", kind="polygon", points=[A, B, C])

        response = self.viewer.get(f"{self.url}/annotations/export", params={"format": "csv"})
        rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"), newline="")))

        point, wall, ramp = rows
        self.assertEqual(
            ("point", "", "POINT Z (303000.0 6161000.0 2.0)"),
            (point["kind"], point["length_2d"], point["wkt"]),
        )
        self.assertEqual(
            ("line", "m", "70.0", "80.0", "30.0", "", ""),
            (
                wall["kind"],
                wall["unit"],
                wall["length_2d"],
                wall["length_3d"],
                wall["height_diff"],
                wall["area"],
                wall["perimeter"],
            ),
        )
        self.assertEqual(
            "LINESTRING Z (303000.0 6161000.0 2.0, 303030.0 6161000.0 2.0, 303030.0 6161040.0 32.0)",
            wall["wkt"],
        )
        self.assertEqual(
            ("polygon", "600.0", "120.0"), (ramp["kind"], ramp["area"], ramp["perimeter"])
        )
        self.assertEqual(
            "POLYGON Z ((303000.0 6161000.0 2.0, 303030.0 6161000.0 2.0, "
            "303030.0 6161040.0 32.0, 303000.0 6161000.0 2.0))",
            ramp["wkt"],
        )


if __name__ == "__main__":
    unittest.main()
