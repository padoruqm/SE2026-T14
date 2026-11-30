from __future__ import annotations

import math
import shutil
import struct
import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.processing.pdal_crop import PdalCropProcessor
from app.services.las_metadata import parse_las_metadata
from las_fixtures import Vlr, build_las, geotiff_key_directory
from test_crop_job import FakeConvert

ORIGIN = (500_000.0, 2_000_000.0, 10.0)
SCALE = 0.01
COLUMNS = 10
ROWS = 6
SPACING = 10.0
CRS = "EPSG:32648"

# Grid of COLUMNS x ROWS points, 10 m apart. Z cycles through 10..20 m so that
# a crop on Z alone selects a known subset: z = 10 + (column + row) % 11.
GRID = tuple(
    (
        ORIGIN[0] + column * SPACING,
        ORIGIN[1] + row * SPACING,
        ORIGIN[2] + (column + row) % 11,
    )
    for column in range(COLUMNS)
    for row in range(ROWS)
)


def _bounds_of(points) -> dict[str, float]:
    xs, ys, zs = zip(*points)
    return {
        "minX": min(xs),
        "minY": min(ys),
        "minZ": min(zs),
        "maxX": max(xs),
        "maxY": max(ys),
        "maxZ": max(zs),
    }


def _inside(region: dict[str, float]) -> list[tuple[float, float, float]]:
    return [
        (x, y, z)
        for x, y, z in GRID
        if region["minX"] <= x <= region["maxX"]
        and region["minY"] <= y <= region["maxY"]
        and region["minZ"] <= z <= region["maxZ"]
    ]


def _fixture_las() -> bytes:
    payload = b"".join(
        struct.pack(
            "<iiiHBBbBHd",
            round((x - ORIGIN[0]) / SCALE),
            round((y - ORIGIN[1]) / SCALE),
            round((z - ORIGIN[2]) / SCALE),
            100,
            0x09,
            2,
            0,
            0,
            0,
            0.0,
        )
        for x, y, z in GRID
    )
    bounds = _bounds_of(GRID)
    return build_las(
        point_count=len(GRID),
        scale=(SCALE, SCALE, SCALE),
        offset=ORIGIN,
        min_xyz=(bounds["minX"], bounds["minY"], bounds["minZ"]),
        max_xyz=(bounds["maxX"], bounds["maxY"], bounds["maxZ"]),
        vlrs=(
            Vlr(
                "LASF_Projection",
                34735,
                geotiff_key_directory((1024, 1), (1025, 1), (2048, 4326), (3072, 32648)),
            ),
        ),
        payload=payload,
    )


# Columns 2-5 (x 20..50 m) and rows 1-3 (y 10..30 m) fall inside; the region edges
# sit halfway between grid points, so no point lies on a boundary.
MIDDLE = {
    "minX": 500_015.0,
    "minY": 2_000_005.0,
    "minZ": 10.0,
    "maxX": 500_055.0,
    "maxY": 2_000_035.0,
    "maxZ": 20.0,
}
# Only the points with z >= 16 m: every column and row, but not every point.
UPPER_Z = {
    "minX": 499_990.0,
    "minY": 1_999_990.0,
    "minZ": 15.5,
    "maxX": 500_100.0,
    "maxY": 2_000_060.0,
    "maxZ": 25.0,
}
# Overlaps the point cloud's bounds but falls between two grid columns.
BETWEEN_POINTS = {**MIDDLE, "minX": 500_012.0, "maxX": 500_018.0}


def _world(*local: tuple[float, float]) -> list[list[float]]:
    return [[ORIGIN[0] + x, ORIGIN[1] + y] for x, y in local]


# A diamond centred between grid points. Its edges satisfy 2|dx| + 3|dy| = 60 and
# every grid point has dx, dy odd multiples of 5, so none can lie on an edge.
DIAMOND = _world((15.0, 25.0), (45.0, 45.0), (75.0, 25.0), (45.0, 5.0))
# A slanted triangle that cuts through the grid; no grid point is near an edge.
TRIANGLE = _world((-5.0, -5.0), (95.0, -5.0), (45.0, 55.0))
# Sits between four grid points, so it holds none.
SLIVER = _world((12.0, 12.0), (18.0, 12.0), (15.0, 18.0))
# Holds the whole point cloud.
COVERING = _world((-20.0, -20.0), (120.0, -20.0), (120.0, 80.0), (-20.0, 80.0))
UPPER_RANGE = {"minZ": 15.5, "maxZ": 25.0}


def _in_polygon(point: tuple[float, float, float], polygon: list[list[float]]) -> bool:
    x, y, _ = point
    inside = False
    for (x1, y1), (x2, y2) in zip(polygon, [*polygon[1:], polygon[0]]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _edge_distance(point: tuple[float, float, float], polygon: list[list[float]]) -> float:
    x, y, _ = point
    nearest = float("inf")
    for (x1, y1), (x2, y2) in zip(polygon, [*polygon[1:], polygon[0]]):
        length = (x2 - x1) ** 2 + (y2 - y1) ** 2
        t = max(0.0, min(1.0, ((x - x1) * (x2 - x1) + (y - y1) * (y2 - y1)) / length))
        nearest = min(nearest, math.hypot(x - x1 - t * (x2 - x1), y - y1 - t * (y2 - y1)))
    return nearest


def _kept(polygon, mode: str, z_range=None) -> list[tuple[float, float, float]]:
    return [
        point
        for point in GRID
        if _in_polygon(point, polygon) == (mode == "inside")
        and (z_range is None or z_range["minZ"] <= point[2] <= z_range["maxZ"])
    ]


class FixtureTest(unittest.TestCase):
    """Checks the fixture itself, so the flow tests below rest on known numbers."""

    def test_the_fixture_declares_its_own_point_count_and_bounds(self) -> None:
        metadata = parse_las_metadata(_fixture_las())

        self.assertEqual(60, metadata.point_count)
        self.assertEqual(CRS, metadata.crs)
        self.assertEqual(
            {
                "minX": 500_000.0,
                "minY": 2_000_000.0,
                "minZ": 10.0,
                "maxX": 500_090.0,
                "maxY": 2_000_050.0,
                "maxZ": 20.0,
            },
            _bounds_of(GRID),
        )

    def test_the_regions_select_a_known_number_of_points(self) -> None:
        self.assertEqual(12, len(_inside(MIDDLE)))
        self.assertEqual(
            {
                "minX": 500_020.0,
                "minY": 2_000_010.0,
                "minZ": 13.0,
                "maxX": 500_050.0,
                "maxY": 2_000_030.0,
                "maxZ": 18.0,
            },
            _bounds_of(_inside(MIDDLE)),
        )
        self.assertEqual(29, len(_inside(UPPER_Z)))
        self.assertEqual(16.0, _bounds_of(_inside(UPPER_Z))["minZ"])
        self.assertEqual([], _inside(BETWEEN_POINTS))

    def test_the_polygons_keep_a_known_number_of_points_clear_of_every_edge(self) -> None:
        for polygon in (DIAMOND, TRIANGLE, SLIVER, COVERING):
            self.assertTrue(all(_edge_distance(p, polygon) > 0.5 for p in GRID))

        self.assertEqual((12, 48), (len(_kept(DIAMOND, "inside")), len(_kept(DIAMOND, "outside"))))
        self.assertEqual((30, 30), (len(_kept(TRIANGLE, "inside")), len(_kept(TRIANGLE, "outside"))))
        self.assertEqual((0, 60), (len(_kept(SLIVER, "inside")), len(_kept(SLIVER, "outside"))))
        self.assertEqual((60, 0), (len(_kept(COVERING, "inside")), len(_kept(COVERING, "outside"))))
        self.assertEqual(
            (10, 19), tuple(len(_kept(DIAMOND, m, UPPER_RANGE)) for m in ("inside", "outside"))
        )


@unittest.skipUnless(shutil.which("pdal"), "PDAL is not installed")
class CropFlowTest(unittest.TestCase):
    """Upload, crop with the real PDAL processor, then read the result back."""

    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.root = Path(temporary_directory.name).resolve()
        settings = Settings(storage_root=self.root, max_upload_bytes=1024 * 1024)
        self.client = TestClient(
            create_app(
                settings,
                FakeConvert(),
                crop_processor=PdalCropProcessor(timeout_seconds=60),
            ),
            raise_server_exceptions=False,
        )
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.source = _fixture_las()
        upload = self.client.post(
            "/api/upload", files={"file": ("grid.las", self.source)}
        )
        self.assertEqual(201, upload.status_code, upload.text)
        self.source_id = upload.json()["id"]

    def _crop(self, region: dict[str, float], **body: object) -> dict:
        return self._crop_body({"bounds": region, **body})

    def _crop_polygon(
        self, polygon: list[list[float]], mode: str, **body: object
    ) -> dict:
        return self._crop_body({"polygon": polygon, "mode": mode, **body})

    def _crop_body(self, body: dict) -> dict:
        response = self.client.post(
            f"/api/pointcloud/{self.source_id}/crop", json=body
        )
        self.assertEqual(202, response.status_code, response.text)
        job_id = response.json()["id"]
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            job = self.client.get(f"/api/job/{job_id}").json()
            if job["state"] in ("succeeded", "failed", "cancelled"):
                return job
            time.sleep(0.05)
        self.fail("crop job did not finish")

    def _assert_result(self, job: dict, expected_points: list, filename: str) -> None:
        self.assertEqual("succeeded", job["state"], job)
        result_id = job["resultId"]
        expected_bounds = _bounds_of(expected_points)

        detail = self.client.get(f"/api/pointcloud/{result_id}").json()
        self.assertEqual("ready", detail["status"])
        self.assertEqual(self.source_id, detail["sourceId"])
        self.assertEqual(filename, detail["filename"])
        self.assertEqual(len(expected_points), detail["metadata"]["pointCount"])
        self.assertEqual(expected_bounds, detail["metadata"]["bounds"])
        self.assertEqual(CRS, detail["metadata"]["crs"])

        download = self.client.get(f"/api/pointcloud/{result_id}/download")
        self.assertEqual(200, download.status_code)
        written = parse_las_metadata(download.content)
        self.assertEqual(len(expected_points), written.point_count)
        self.assertEqual(CRS, written.crs)
        self.assertEqual(
            expected_bounds,
            {
                "minX": written.bounds.minX,
                "minY": written.bounds.minY,
                "minZ": written.bounds.minZ,
                "maxX": written.bounds.maxX,
                "maxY": written.bounds.maxY,
                "maxZ": written.bounds.maxZ,
            },
        )

    def test_a_crop_keeps_exactly_the_points_inside_the_region(self) -> None:
        for output_format in ("las", "laz"):
            with self.subTest(output_format=output_format):
                job = self._crop(MIDDLE, outputFormat=output_format)

                self._assert_result(job, _inside(MIDDLE), f"grid-crop.{output_format}")

    def test_a_crop_on_the_height_range_alone_keeps_the_known_subset(self) -> None:
        job = self._crop(UPPER_Z)

        self._assert_result(job, _inside(UPPER_Z), "grid-crop.laz")

    def test_a_polygon_keeps_exactly_the_points_inside_or_outside_it(self) -> None:
        for name, polygon in (("diamond", DIAMOND), ("triangle", TRIANGLE)):
            kept = {}
            for mode in ("inside", "outside"):
                with self.subTest(polygon=name, mode=mode):
                    job = self._crop_polygon(polygon, mode)

                    kept[mode] = _kept(polygon, mode)
                    self._assert_result(job, kept[mode], "grid-crop.laz")
            self.assertEqual(len(GRID), len(kept["inside"]) + len(kept["outside"]))

    def test_a_polygon_crop_writes_las_and_laz(self) -> None:
        for output_format in ("las", "laz"):
            with self.subTest(output_format=output_format):
                job = self._crop_polygon(DIAMOND, "inside", outputFormat=output_format)

                self._assert_result(
                    job, _kept(DIAMOND, "inside"), f"grid-crop.{output_format}"
                )

    def test_a_closing_vertex_gives_the_same_result(self) -> None:
        job = self._crop_polygon([*DIAMOND, DIAMOND[0]], "inside")

        self._assert_result(job, _kept(DIAMOND, "inside"), "grid-crop.laz")

    def test_a_height_range_limits_a_polygon_crop(self) -> None:
        for mode in ("inside", "outside"):
            with self.subTest(mode=mode):
                job = self._crop_polygon(DIAMOND, mode, zRange=UPPER_RANGE)

                expected = _kept(DIAMOND, mode, UPPER_RANGE)
                self.assertEqual(16.0, _bounds_of(expected)["minZ"])
                self._assert_result(job, expected, "grid-crop.laz")

    def test_a_polygon_holding_no_points_fails_with_empty_result(self) -> None:
        for polygon, mode in ((SLIVER, "inside"), (COVERING, "outside")):
            with self.subTest(mode=mode):
                job = self._crop_polygon(polygon, mode)

                self.assertEqual("failed", job["state"])
                self.assertEqual("EMPTY_RESULT", job["error"]["code"])
                self.assertIsNone(job["resultId"])
        self.assertEqual(
            [f"{self.source_id}.las"],
            sorted(p.name for p in (self.root / "uploads").iterdir()),
        )

    def test_a_polygon_off_the_point_cloud_is_refused_without_a_job(self) -> None:
        far = [[x + 10_000.0, y] for x, y in DIAMOND]

        response = self.client.post(
            f"/api/pointcloud/{self.source_id}/crop",
            json={"polygon": far, "mode": "inside"},
        )

        self.assertEqual(422, response.status_code)
        self.assertEqual("VALIDATION_ERROR", response.json()["error"]["code"])
        self.assertEqual(
            [f"{self.source_id}.las"],
            sorted(p.name for p in (self.root / "uploads").iterdir()),
        )

    def test_a_region_between_points_fails_with_empty_result(self) -> None:
        job = self._crop(BETWEEN_POINTS)

        self.assertEqual("failed", job["state"])
        self.assertEqual("EMPTY_RESULT", job["error"]["code"])
        self.assertIsNone(job["resultId"])
        self.assertEqual(
            [f"{self.source_id}.las"],
            sorted(p.name for p in (self.root / "uploads").iterdir()),
        )

    def test_the_source_is_unchanged_after_cropping(self) -> None:
        self._crop(MIDDLE)

        self.assertEqual(
            self.source, (self.root / "uploads" / f"{self.source_id}.las").read_bytes()
        )
        source = self.client.get(f"/api/pointcloud/{self.source_id}").json()
        self.assertEqual(len(GRID), source["metadata"]["pointCount"])
        self.assertEqual(_bounds_of(GRID), source["metadata"]["bounds"])


if __name__ == "__main__":
    unittest.main()
