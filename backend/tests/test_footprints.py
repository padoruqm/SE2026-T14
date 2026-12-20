from __future__ import annotations

import unittest

from pyproj import Transformer

from app.core.errors import InvalidPointCloudError
from app.services.footprints import (
    footprint_wgs84,
    footprints_overlap,
    overlap_fraction,
    ring_area_km2,
    ring_bounds,
)
from app.services.las_metadata import LasBounds


def square(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


class OverlapFractionTest(unittest.TestCase):
    def test_half_overlap_is_half_of_the_smaller_polygon(self) -> None:
        self.assertAlmostEqual(0.5, overlap_fraction(square(0, 0, 1, 1), square(0.5, 0, 1.5, 1)))

    def test_a_polygon_inside_another_counts_fully(self) -> None:
        self.assertAlmostEqual(1.0, overlap_fraction(square(0, 0, 10, 10), square(2, 2, 3, 3)))

    def test_disjoint_and_edge_sharing_polygons_do_not_overlap(self) -> None:
        self.assertEqual(0.0, overlap_fraction(square(0, 0, 1, 1), square(2, 0, 3, 1)))
        self.assertEqual(0.0, overlap_fraction(square(0, 0, 1, 1), square(1, 0, 2, 1)))

    def test_winding_does_not_matter(self) -> None:
        clockwise = list(reversed(square(0.5, 0, 1.5, 1)))
        self.assertAlmostEqual(0.5, overlap_fraction(square(0, 0, 1, 1), clockwise))

    def test_a_rotated_quad_is_clipped_exactly(self) -> None:
        diamond = [[0.5, -0.5], [1.5, 0.5], [0.5, 1.5], [-0.5, 0.5], [0.5, -0.5]]
        # The diamond (area 2) contains the unit square (area 1) fully.
        self.assertAlmostEqual(1.0, overlap_fraction(square(0, 0, 1, 1), diamond))
        # Square [1,2]x[0,1] meets the diamond in a triangle of area 1/4.
        self.assertAlmostEqual(0.25, overlap_fraction(square(1, 0, 2, 1), diamond))

    def test_the_threshold_is_one_percent_of_the_smaller_one(self) -> None:
        self.assertTrue(footprints_overlap(square(0, 0, 1, 1), square(0.985, 0, 2, 1)))
        self.assertFalse(footprints_overlap(square(0, 0, 1, 1), square(0.995, 0, 2, 1)))

    def test_noise_from_reprojected_shared_edges_is_exactly_zero(self) -> None:
        sliver = [[1 - 1e-12, 0], [2, 0], [2, 1], [1 - 1e-12, 1], [1 - 1e-12, 0]]

        self.assertEqual(0.0, overlap_fraction(square(0, 0, 1, 1), sliver))


class FootprintWgs84Test(unittest.TestCase):
    def test_a_ring_of_four_corners_closed_in_lon_lat_order(self) -> None:
        bounds = LasBounds(330000, 6236000, 0, 332000, 6238000, 10)
        ring = footprint_wgs84(bounds, "EPSG:28356")

        self.assertEqual(5, len(ring))
        self.assertEqual(ring[0], ring[-1])
        to_wgs84 = Transformer.from_crs("EPSG:28356", "EPSG:4326", always_xy=True)
        for corner, (x, y) in zip(
            ring, [(330000, 6236000), (332000, 6236000), (332000, 6238000), (330000, 6238000)]
        ):
            expected = to_wgs84.transform(x, y)
            self.assertAlmostEqual(expected[0], corner[0], places=6)
            self.assertAlmostEqual(expected[1], corner[1], places=6)
        self.assertAlmostEqual(151.1, ring[0][0], delta=0.1)
        self.assertAlmostEqual(-33.97, ring[0][1], delta=0.1)

    def test_area_and_bounds_of_a_ring(self) -> None:
        ring = footprint_wgs84(LasBounds(330000, 6236000, 0, 332000, 6238000, 10), "EPSG:28356")

        self.assertAlmostEqual(4.0, ring_area_km2(ring), delta=0.01)
        west, south, east, north = ring_bounds(ring)
        self.assertLess(west, east)
        self.assertLess(south, north)
        self.assertEqual(min(p[0] for p in ring), west)

    def test_an_unknown_crs_is_an_invalid_point_cloud(self) -> None:
        with self.assertRaises(InvalidPointCloudError):
            footprint_wgs84(LasBounds(0, 0, 0, 1, 1, 1), "EPSG:999999")


if __name__ == "__main__":
    unittest.main()
