from __future__ import annotations

import math
import shutil
import unittest

from site_fixtures import (
    ALL_POINTS,
    CRS,
    SITE,
    SiteApiCase,
    bounds_of,
    edge_distance,
    in_polygon,
    pdal_class,
    site_points,
)

from app.processing.pdal_site import PdalSiteProcessor, read_scale
from app.services.las_metadata import parse_las_metadata

KEEP = [2, 3, 4, 5, 6, 9]
BOX_CENTER = [300_095.0, 6_160_020.0, 15.0]
BOX_SIZE = [40.0, 20.0, 9.0]
BOX_ROTATION = math.pi / 6
DIAMOND = [
    [300_065.0, 6_160_020.0],
    [300_095.0, 6_160_045.0],
    [300_125.0, 6_160_020.0],
    [300_095.0, 6_159_995.0],
]
Z_RANGE = {"minZ": 12.5, "maxZ": 15.5}
SLIVER = [[300_051.0, 6_160_011.0], [300_059.0, 6_160_011.0], [300_055.0, 6_160_019.0]]


def _box_ring() -> list[list[float]]:
    hx, hy = BOX_SIZE[0] / 2, BOX_SIZE[1] / 2
    cos, sin = math.cos(BOX_ROTATION), math.sin(BOX_ROTATION)
    return [
        [BOX_CENTER[0] + dx * cos - dy * sin, BOX_CENTER[1] + dx * sin + dy * cos]
        for dx, dy in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy))
    ]


def kept_by_class(points, keep, exclude_overlap):  # type: ignore[no-untyped-def]
    return [p for p in points if pdal_class(p) in keep and not (exclude_overlap and p[3] == 12)]


def kept_by_box(points):  # type: ignore[no-untyped-def]
    low, high = BOX_CENTER[2] - BOX_SIZE[2] / 2, BOX_CENTER[2] + BOX_SIZE[2] / 2
    return [p for p in points if in_polygon(p, _box_ring()) and low <= p[2] <= high]


def kept_by_polygon(points, polygon, mode, z_range=None):  # type: ignore[no-untyped-def]
    def selected(p):  # type: ignore[no-untyped-def]
        return in_polygon(p, polygon) and (
            z_range is None or z_range["minZ"] <= p[2] <= z_range["maxZ"]
        )

    return [p for p in points if selected(p) == (mode == "inside")]


class SiteFixtureTest(unittest.TestCase):
    """The expected numbers, from the point model alone."""

    def test_the_site_spans_two_tiles_and_keeps_a_known_number_of_points(self) -> None:
        inside = site_points()

        self.assertEqual(30, len(inside))
        self.assertEqual({0, 1}, {int((p[0] - 300_000) // 100) for p in inside})
        self.assertTrue(all(edge_distance(p, SITE) >= 5.0 for p in ALL_POINTS))
        self.assertEqual(
            {
                "minX": 300_050.0,
                "minY": 6_160_010.0,
                "minZ": 10.0,
                "maxX": 300_140.0,
                "maxY": 6_160_030.0,
                "maxZ": 20.0,
            },
            bounds_of(inside),
        )

    def test_the_recipe_ops_select_known_numbers(self) -> None:
        inside = site_points()
        self.assertEqual(3, sum(1 for p in inside if p[3] == 12))
        self.assertEqual(24, len(kept_by_class(inside, KEEP, True)))
        self.assertEqual(24, len(kept_by_class(inside, KEEP, False)))
        self.assertEqual(27, len(kept_by_class(inside, [0, *KEEP], False)))
        self.assertEqual(24, len(kept_by_class(inside, [0, *KEEP], True)))
        self.assertEqual(8, sum(1 for p in inside if in_polygon(p, _box_ring())))
        self.assertEqual(5, len(kept_by_box(inside)))
        self.assertGreater(min(edge_distance(p, _box_ring()) for p in inside), 1.0)
        self.assertGreater(min(edge_distance(p, DIAMOND) for p in inside), 1.0)
        self.assertEqual(14, len(kept_by_polygon(inside, DIAMOND, "inside")))
        self.assertEqual(16, len(kept_by_polygon(inside, DIAMOND, "outside")))
        self.assertEqual(28, len(kept_by_polygon(inside, DIAMOND, "outside", Z_RANGE)))
        self.assertEqual(0, len(kept_by_polygon(inside, SLIVER, "inside")))


@unittest.skipUnless(shutil.which("pdal"), "PDAL is not installed")
class SiteBuildFlowTest(SiteApiCase):
    """Builds with the real PDAL pipeline; PotreeConverter is faked."""

    def make_site_processor(self) -> PdalSiteProcessor:
        return PdalSiteProcessor(timeout_seconds=60)

    def _build(self, site_id: str, *ops: dict) -> dict:
        response = self.patch(site_id, recipe={"version": 1, "ops": list(ops)})
        self.assertEqual(200, response.status_code, response.text)
        return self.build(site_id)

    def _assert_dataset(self, site_id: str, expected: list) -> dict:  # type: ignore[type-arg]
        site = self.site(site_id)
        self.assertEqual("ready", site["status"], site)
        self.assertEqual(len(expected), site["pointCount"])
        for key, value in bounds_of(expected).items():
            self.assertAlmostEqual(value, site["bounds"][key], places=6, msg=key)
        download = self.vera.get(f"/api/pointcloud/{site['datasetId']}/download")
        self.assertEqual(200, download.status_code)
        written = parse_las_metadata(download.content)
        self.assertEqual(len(expected), written.point_count)
        self.assertEqual(CRS, written.crs)
        return site

    def test_a_site_across_two_tiles_with_their_own_offsets_keeps_exactly_its_points(self) -> None:
        site = self.new_site()

        job = self.build(site["id"])

        self.assertEqual("succeeded", job["state"], job)
        built = self._assert_dataset(site["id"], site_points())
        self.assertEqual([self.tiles[0]["id"], self.tiles[1]["id"]], built["tileIds"])
        stored = next((self.root / "uploads").glob(f"{built['datasetId']}.*"))
        self.assertEqual(".laz", stored.suffix)
        self.assertEqual((0.001, 0.001, 0.001), read_scale(stored))

    def test_las_and_laz_exports_keep_points_bounds_range_and_read_only_viewer(self) -> None:
        site = self.new_site()
        build = self.build(site["id"])
        self.assertEqual("succeeded", build["state"], build)
        expected_bounds = bounds_of(site_points())

        for fmt in ("las", "laz"):
            with self.subTest(format=fmt):
                job = self.export(site["id"], fmt)
                self.assertEqual("succeeded", job["state"], job)
                export_id = job["resultId"]
                download_url = f"/api/exports/{export_id}/download"
                downloaded = self.vera.get(download_url)
                self.assertEqual(200, downloaded.status_code)
                self.assertEqual(
                    206,
                    self.vera.get(download_url, headers={"Range": "bytes=0-3"}).status_code,
                )
                metadata = parse_las_metadata(downloaded.content)
                self.assertEqual(len(site_points()), metadata.point_count)
                for name, value in expected_bounds.items():
                    self.assertAlmostEqual(
                        value, getattr(metadata.bounds, name), places=6, msg=name
                    )

                viewer_job = self.vera.post(f"/api/exports/{export_id}/viewer")
                self.assertEqual(202, viewer_job.status_code, viewer_job.text)
                self.assertEqual("succeeded", self.wait(viewer_job.json()["id"])["state"])
                export = self.vera.get(f"/api/exports/{export_id}").json()
                self.assertEqual(
                    200,
                    self.vera.get(export["viewerUrl"]).status_code,
                )

    def test_the_class_filter_and_the_overlap_flag(self) -> None:
        site = self.new_site()
        inside = site_points()
        for keep, exclude in ((KEEP, True), ([0, *KEEP], False), ([0, *KEEP], True)):
            with self.subTest(keep=keep, exclude=exclude):
                op = {"type": "classFilter", "keep": keep, "excludeOverlap": exclude}

                job = self._build(site["id"], op)

                self.assertEqual("succeeded", job["state"], job)
                self._assert_dataset(site["id"], kept_by_class(inside, keep, exclude))

    def test_a_rotated_box_keeps_exactly_the_points_inside_it(self) -> None:
        site = self.new_site()
        op = {
            "type": "box",
            "center": BOX_CENTER,
            "size": BOX_SIZE,
            "rotationZ": BOX_ROTATION,
            "mode": "inside",
        }

        job = self._build(site["id"], op)

        self.assertEqual("succeeded", job["state"], job)
        self._assert_dataset(site["id"], kept_by_box(site_points()))

    def test_a_polygon_removes_the_points_inside_it_with_and_without_a_height_range(self) -> None:
        site = self.new_site()
        inside = site_points()
        for mode, z_range in (
            ("outside", None),
            ("outside", Z_RANGE),
            ("inside", None),
            ("inside", Z_RANGE),
        ):
            with self.subTest(mode=mode, z_range=z_range):
                op = {"type": "polygon", "mode": mode, "polygon": DIAMOND, "zRange": z_range}

                job = self._build(site["id"], op)

                self.assertEqual("succeeded", job["state"], job)
                self._assert_dataset(site["id"], kept_by_polygon(inside, DIAMOND, mode, z_range))

    def test_ops_chain_in_order(self) -> None:
        site = self.new_site()
        ops = (
            {"type": "classFilter", "keep": [0, *KEEP], "excludeOverlap": True},
            {"type": "polygon", "mode": "outside", "polygon": DIAMOND, "zRange": Z_RANGE},
        )

        job = self._build(site["id"], *ops)

        self.assertEqual("succeeded", job["state"], job)
        expected = kept_by_polygon(
            kept_by_class(site_points(), [0, *KEEP], True), DIAMOND, "outside", Z_RANGE
        )
        self.assertEqual(22, len(expected))
        self._assert_dataset(site["id"], expected)

    def test_an_empty_result_fails_and_keeps_the_previous_dataset(self) -> None:
        site = self.new_site()
        dataset_id = self.build(site["id"])["resultId"]

        job = self._build(
            site["id"], {"type": "polygon", "mode": "inside", "polygon": SLIVER, "zRange": None}
        )

        self.assertEqual(("failed", "EMPTY_RESULT"), (job["state"], job["error"]["code"]))
        failed = self.site(site["id"])
        self.assertEqual("failed", failed["status"])
        self.assertEqual("The site and its recipe keep no points", failed["error"])
        self.assertEqual(dataset_id, failed["datasetId"])
        self.assertEqual(200, self.vera.get(f"/api/pointcloud/{dataset_id}").status_code)

    def test_a_rebuild_replaces_the_dataset_and_deletes_the_old_one(self) -> None:
        site = self.new_site()
        first = self.build(site["id"])["resultId"]

        second = self._build(
            site["id"], {"type": "classFilter", "keep": KEEP, "excludeOverlap": True}
        )["resultId"]

        self.assertNotEqual(first, second)
        self.assertEqual(404, self.vera.get(f"/api/pointcloud/{first}").status_code)
        self._assert_dataset(site["id"], kept_by_class(site_points(), KEEP, True))


if __name__ == "__main__":
    unittest.main()
