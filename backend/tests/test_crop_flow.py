from __future__ import annotations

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
        response = self.client.post(
            f"/api/pointcloud/{self.source_id}/crop",
            json={"bounds": region, **body},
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
