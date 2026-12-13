"""Grid tiles with known points for site build tests.

Three tiles of one survey (`Grid_000N.las`, EPSG:28356, LAS 1.2, point format
1), each 10 x 6 points 10 m apart, side by side along X with a 10 m gap:
tile N covers X 300000 + 100 N .. + 90, Y 6160000 .. 6160050. Every tile has
scale 0.001 and its OWN offset, so merging them without an explicit writer
scale and offset overflows int32 (Y / 0.001 is above 2^31).
"""

from __future__ import annotations

import math
import shutil
import struct
import tempfile
import threading
import time
import unittest
from collections.abc import Sequence
from pathlib import Path

from auth_fixtures import FakeClock, secured_settings, signed_in
from las_fixtures import Vlr, build_las, geotiff_key_directory
from pyproj import Transformer
from test_crop_job import FakeConvert

from app.main import create_app
from app.services.las_metadata import LasBounds, LasMetadata, parse_las_metadata

CRS = "EPSG:28356"
SCALE = 0.001
COLUMNS = 10
ROWS = 6
SPACING = 10.0
X0, Y0 = 300_000.0, 6_160_000.0
# Class 12 is LAS 1.2 "overlap": PDAL reads it as Classification 0, Overlap 1.
CLASSES = (2, 3, 5, 6, 9, 12, 1, 4)
OFFSETS = (
    (300_000.0, 6_160_000.0, 0.0),
    (300_123.456, 6_160_011.0, 5.0),
    (300_200.5, 6_159_990.25, -3.0),
)

Point = tuple[float, float, float, int]


def tile_points(index: int) -> list[Point]:
    points = []
    for column in range(COLUMNS):
        for row in range(ROWS):
            global_column = index * COLUMNS + column
            points.append(
                (
                    X0 + 100.0 * index + SPACING * column,
                    Y0 + SPACING * row,
                    10.0 + (global_column + row) % 11,
                    CLASSES[(global_column + 2 * row) % len(CLASSES)],
                )
            )
    return points


def las_file(
    points: Sequence[Point],
    offset: tuple[float, float, float],
    scale: float = SCALE,
    epsg: int = 28356,
) -> bytes:
    payload = b"".join(
        struct.pack(
            "<iiiHBBbBHd",
            round((x - offset[0]) / scale),
            round((y - offset[1]) / scale),
            round((z - offset[2]) / scale),
            100,
            0x09,
            classification,
            0,
            0,
            0,
            0.0,
        )
        for x, y, z, classification in points
    )
    xs, ys, zs = [p[0] for p in points], [p[1] for p in points], [p[2] for p in points]
    return build_las(
        point_count=len(points),
        scale=(scale, scale, scale),
        offset=offset,
        min_xyz=(min(xs), min(ys), min(zs)),
        max_xyz=(max(xs), max(ys), max(zs)),
        vlrs=(Vlr("LASF_Projection", 34735, geotiff_key_directory((3072, epsg))),),
        payload=payload,
    )


def grid_tile(index: int) -> bytes:
    return las_file(tile_points(index), OFFSETS[index])


ALL_POINTS = [p for index in range(3) for p in tile_points(index)]

# The site: a rectangle across the gap between tiles 0 and 1, edges 5 m from
# every point. Columns X 300050..300140 and rows Y 6160010..6160030: 30 points.
SITE = [
    [300_045.0, 6_160_005.0],
    [300_145.0, 6_160_005.0],
    [300_145.0, 6_160_035.0],
    [300_045.0, 6_160_035.0],
]
# A survey of the same ground (another layer); none of its points may appear.
OTHER_SURVEY = [(x, y, 100.0, 2) for x, y, _, _ in tile_points(0)]

_TO_WGS84 = Transformer.from_crs(CRS, "EPSG:4326", always_xy=True)


def to_wgs84(ring: Sequence[Sequence[float]]) -> list[list[float]]:
    return [list(_TO_WGS84.transform(x, y)) for x, y in ring]


def in_polygon(point: Sequence[float], polygon: Sequence[Sequence[float]]) -> bool:
    x, y = point[0], point[1]
    inside = False
    for (x1, y1), (x2, y2) in zip(polygon, [*polygon[1:], polygon[0]]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def edge_distance(point: Sequence[float], polygon: Sequence[Sequence[float]]) -> float:
    x, y = point[0], point[1]
    nearest = float("inf")
    for (x1, y1), (x2, y2) in zip(polygon, [*polygon[1:], polygon[0]]):
        length = (x2 - x1) ** 2 + (y2 - y1) ** 2
        t = max(0.0, min(1.0, ((x - x1) * (x2 - x1) + (y - y1) * (y2 - y1)) / length))
        nearest = min(nearest, math.hypot(x - x1 - t * (x2 - x1), y - y1 - t * (y2 - y1)))
    return nearest


def site_points() -> list[Point]:
    return [p for p in ALL_POINTS if in_polygon(p, SITE)]


def pdal_class(point: Point) -> int:
    return 0 if point[3] == 12 else point[3]


def bounds_of(points: Sequence[Point]) -> dict[str, float]:
    xs, ys, zs = [p[0] for p in points], [p[1] for p in points], [p[2] for p in points]
    return {
        "minX": min(xs),
        "minY": min(ys),
        "minZ": min(zs),
        "maxX": max(xs),
        "maxY": max(ys),
        "maxZ": max(zs),
    }


class FakeSiteProcessor:
    """Stands in for PdalSiteProcessor: writes a LAS header with `point_count`
    points over the polygon's extent. `hold` keeps a build running until
    `release` is set."""

    def __init__(self, point_count: int = 30, hold: bool = False, error: Exception | None = None):
        self.point_count = point_count
        self.error = error
        self.builds: list[tuple[list[Path], list, list]] = []
        self.started = threading.Event()
        self.release = threading.Event()
        if not hold:
            self.release.set()

    def build(self, inputs, polygon, ops, output: Path) -> LasMetadata:
        self.builds.append((list(inputs), [list(p) for p in polygon], [dict(o) for o in ops]))
        self.started.set()
        if not self.release.wait(timeout=10):
            raise TimeoutError("test site processor was not released")
        if self.error is not None:
            raise self.error
        xs, ys = [p[0] for p in polygon], [p[1] for p in polygon]
        bounds = LasBounds(min(xs), min(ys), 10.0, max(xs), max(ys), 20.0)
        return self._write(output, bounds, self.point_count)

    def export(self, input_path: Path, output: Path) -> LasMetadata:
        self.started.set()
        if not self.release.wait(timeout=10):
            raise TimeoutError("test export processor was not released")
        if self.error is not None:
            raise self.error
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(input_path, output)
        return parse_las_metadata(output.read_bytes())

    def translate(self, source: Path, output: Path) -> LasMetadata:
        from app.processing.pdal_crop import _read_metadata

        metadata = _read_metadata(source)
        return self._write(output, metadata.bounds, metadata.point_count)

    @staticmethod
    def _write(output: Path, bounds: LasBounds, count: int) -> LasMetadata:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(
            build_las(
                point_count=count,
                min_xyz=(bounds.minX, bounds.minY, bounds.minZ),
                max_xyz=(bounds.maxX, bounds.maxY, bounds.maxZ),
                vlrs=(Vlr("LASF_Projection", 34735, geotiff_key_directory((3072, 28356))),),
            )
        )
        return LasMetadata(count, bounds, CRS)


class SiteApiCase(unittest.TestCase):
    """A secured app with a project holding the three grid tiles and a second
    survey over tile 0. `alice` holds the lock, `bob` is an editor without it,
    `vera` is a viewer. Subclasses pick the site processor."""

    project_name = "Kiama 2011"
    site_warn_points = 50_000_000
    site_max_points = 150_000_000

    def make_site_processor(self):  # type: ignore[no-untyped-def]
        return FakeSiteProcessor()

    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.root = Path(temporary_directory.name).resolve()
        self.clock = FakeClock()
        self.convert = FakeConvert()
        self.pdal = self.make_site_processor()
        self.app = self.make_app()
        self.alice = signed_in(self, self.app, "alice")
        self.bob = signed_in(self, self.app, "bob")
        self.vera = signed_in(self, self.app, "vera")
        created = self.alice.post("/api/projects", json={"name": self.project_name})
        self.project_id = created.json()["id"]
        self.url = f"/api/projects/{self.project_id}"
        self.assertEqual(200, self.alice.post(f"{self.url}/lock").status_code)
        self.tiles = [
            self.upload(f"Grid_000{index + 1}.las", grid_tile(index)) for index in range(3)
        ]
        self.other = self.upload("Other_0001.las", las_file(OTHER_SURVEY, OFFSETS[0]))

    def make_app(self):  # type: ignore[no-untyped-def]
        return create_app(
            secured_settings(
                self.root,
                max_upload_bytes=4 * 1024 * 1024,
                site_warn_points=self.site_warn_points,
                site_max_points=self.site_max_points,
            ),
            self.convert,
            clock=self.clock,
            site_processor=self.pdal,
        )

    def upload(self, name: str, content: bytes) -> dict:
        response = self.alice.post(
            f"{self.url}/tiles", files={"file": (name, content, "application/octet-stream")}
        )
        self.assertEqual(201, response.status_code, response.text)
        return response.json()

    def create_site(self, name: str = "Beach", ring=SITE, client=None, **body):  # type: ignore[no-untyped-def]
        payload = {"name": name, "polygon": to_wgs84(ring), **body}
        return (client or self.alice).post(f"{self.url}/sites", json=payload)

    def new_site(self, name: str = "Beach", ring=SITE, **body) -> dict:  # type: ignore[no-untyped-def]
        response = self.create_site(name, ring, **body)
        self.assertEqual(201, response.status_code, response.text)
        return response.json()

    def patch(self, site_id: str, client=None, **body):  # type: ignore[no-untyped-def]
        return (client or self.alice).patch(f"/api/sites/{site_id}", json=body)

    def wait(self, job_id: str, timeout: float = 60) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            job = self.alice.get(f"/api/job/{job_id}").json()
            if job["state"] in ("succeeded", "failed", "cancelled"):
                return job
            time.sleep(0.02)
        self.fail("job did not finish")

    def build(self, site_id: str) -> dict:
        response = self.alice.post(f"/api/sites/{site_id}/build")
        self.assertEqual(202, response.status_code, response.text)
        self.assertEqual("site-build", response.json()["type"])
        return self.wait(response.json()["id"])

    def site(self, site_id: str) -> dict:
        return self.vera.get(f"/api/sites/{site_id}").json()

    def export(self, site_id: str, fmt: str = "laz", **body) -> dict:  # type: ignore[no-untyped-def]
        response = self.alice.post(f"/api/sites/{site_id}/exports", json={"format": fmt, **body})
        self.assertEqual(202, response.status_code, response.text)
        self.assertEqual("export", response.json()["type"])
        return self.wait(response.json()["id"])
