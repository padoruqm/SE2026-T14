from __future__ import annotations

import unittest

from app.services.crop_polygon import (
    MAX_POLYGON_VERTICES,
    CropPolygonError,
    validate_crop_polygon,
)
from app.services.las_metadata import LasBounds

DATASET = LasBounds(minX=0.0, minY=0.0, minZ=10.0, maxX=100.0, maxY=50.0, maxZ=20.0)
SQUARE = [[10.0, 10.0], [30.0, 10.0], [30.0, 30.0], [10.0, 30.0]]
TRIANGLE = [[10.0, 10.0], [50.0, 10.0], [30.0, 40.0]]
BOWTIE = [[10.0, 10.0], [30.0, 30.0], [30.0, 10.0], [10.0, 30.0]]


def refused(polygon, z_range=None, dataset: LasBounds = DATASET) -> str:
    with unittest.TestCase().assertRaises(CropPolygonError) as caught:
        validate_crop_polygon(polygon, dataset, z_range)
    return str(caught.exception)


class ValidateCropPolygonTest(unittest.TestCase):
    def test_accepts_a_simple_polygon_and_returns_its_ring(self) -> None:
        self.assertEqual(
            [(10.0, 10.0), (30.0, 10.0), (30.0, 30.0), (10.0, 30.0)],
            validate_crop_polygon(SQUARE, DATASET),
        )

    def test_accepts_either_winding_and_integers(self) -> None:
        validate_crop_polygon(list(reversed(SQUARE)), DATASET)
        validate_crop_polygon([[10, 10], [30, 10], [20, 30]], DATASET)

    def test_accepts_a_concave_polygon(self) -> None:
        arrow = [[10.0, 10.0], [40.0, 10.0], [25.0, 20.0], [40.0, 40.0], [10.0, 40.0]]

        validate_crop_polygon(arrow, DATASET)

    def test_accepts_a_closing_vertex_and_drops_it(self) -> None:
        self.assertEqual(
            [(10.0, 10.0), (50.0, 10.0), (30.0, 40.0)],
            validate_crop_polygon([*TRIANGLE, TRIANGLE[0]], DATASET),
        )

    def test_drops_consecutive_repeated_vertices(self) -> None:
        polygon = [TRIANGLE[0], TRIANGLE[1], TRIANGLE[1], TRIANGLE[2]]

        self.assertEqual(3, len(validate_crop_polygon(polygon, DATASET)))

    def test_accepts_a_polygon_that_only_partly_overlaps(self) -> None:
        validate_crop_polygon([[-50.0, -50.0], [20.0, -50.0], [20.0, 20.0]], DATASET)

    def test_accepts_a_polygon_that_contains_the_whole_point_cloud(self) -> None:
        validate_crop_polygon(
            [[-10.0, -10.0], [200.0, -10.0], [200.0, 200.0], [-10.0, 200.0]], DATASET
        )

    def test_refuses_fewer_than_three_distinct_vertices(self) -> None:
        for polygon in (
            [],
            [[10.0, 10.0]],
            [[10.0, 10.0], [20.0, 20.0]],
            [[10.0, 10.0], [20.0, 20.0], [10.0, 10.0]],
            [[10.0, 10.0], [10.0, 10.0], [20.0, 20.0]],
        ):
            with self.subTest(polygon=polygon):
                self.assertIn("three", refused(polygon))

    def test_refuses_vertices_that_are_not_finite_numbers(self) -> None:
        for bad in (float("nan"), float("inf"), float("-inf"), True, "5", None):
            with self.subTest(bad=bad):
                polygon = [[10.0, 10.0], [30.0, 10.0], [bad, 30.0]]
                self.assertIn("finite", refused(polygon))

    def test_refuses_vertices_that_are_not_pairs(self) -> None:
        self.assertIn("[x, y]", refused([[10.0, 10.0], [30.0, 10.0], [20.0, 30.0, 5.0]]))
        self.assertIn("[x, y]", refused([[10.0, 10.0], [30.0, 10.0], [20.0]]))

    def test_refuses_a_polygon_that_crosses_itself(self) -> None:
        self.assertIn("intersect", refused(BOWTIE))

    def test_refuses_a_polygon_that_touches_itself(self) -> None:
        pinched = [
            [10.0, 10.0],
            [30.0, 10.0],
            [20.0, 20.0],
            [30.0, 30.0],
            [10.0, 30.0],
            [20.0, 20.0],
        ]
        self.assertIn("intersect", refused(pinched))

    def test_refuses_a_vertex_resting_on_a_distant_edge(self) -> None:
        t_shape = [[10.0, 10.0], [30.0, 10.0], [20.0, 10.0], [20.0, 30.0]]

        self.assertIn("intersect", refused(t_shape))

    def test_refuses_an_edge_that_folds_back_on_its_neighbour(self) -> None:
        spike = [[10.0, 10.0], [40.0, 10.0], [20.0, 10.0], [20.0, 30.0]]

        self.assertIn("intersect", refused(spike))

    def test_refuses_a_polygon_without_area(self) -> None:
        for polygon in (
            [[10.0, 10.0], [20.0, 20.0], [30.0, 30.0]],
            [[10.0, 10.0], [20.0, 10.0], [30.0, 10.0], [40.0, 10.0]],
        ):
            with self.subTest(polygon=polygon):
                self.assertIn("no area", refused(polygon))

    def test_refuses_a_polygon_off_the_point_cloud(self) -> None:
        for offset in ((500.0, 0.0), (0.0, -500.0), (101.0, 51.0)):
            with self.subTest(offset=offset):
                moved = [[x + offset[0], y + offset[1]] for x, y in SQUARE]
                self.assertIn("does not overlap", refused(moved))

    def test_refuses_a_polygon_that_only_touches_the_point_cloud(self) -> None:
        touching = [[100.0, 10.0], [120.0, 10.0], [120.0, 30.0], [100.0, 30.0]]
        corner = [[100.0, 50.0], [120.0, 50.0], [120.0, 70.0]]

        self.assertIn("does not overlap", refused(touching))
        self.assertIn("does not overlap", refused(corner))

    def test_refuses_a_polygon_whose_bounding_box_overlaps_but_it_does_not(self) -> None:
        # Both triangles' bounding boxes cover the point cloud's corner (0, 50).
        away = [[-20.0, 40.0], [-20.0, 70.0], [10.0, 70.0]]
        across = [[-20.0, 10.0], [-20.0, 70.0], [20.0, 70.0]]

        self.assertIn("does not overlap", refused(away))
        validate_crop_polygon(across, DATASET)

    def test_refuses_a_polygon_with_too_many_vertices(self) -> None:
        count = MAX_POLYGON_VERTICES + 1
        step = 40.0 / count
        polygon = [[10.0 + step * i, 10.0 + (i % 2) * 1.0] for i in range(count)]

        self.assertIn("at most", refused(polygon))

    def test_accepts_a_height_range_that_overlaps(self) -> None:
        validate_crop_polygon(SQUARE, DATASET, {"minZ": 15.0, "maxZ": 500.0})
        validate_crop_polygon(SQUARE, DATASET, {"minZ": 20.0, "maxZ": 25.0})
        validate_crop_polygon(SQUARE, DATASET, {"minZ": 12.0, "maxZ": 12.0})

    def test_refuses_a_reversed_height_range(self) -> None:
        self.assertIn("minZ", refused(SQUARE, {"minZ": 18.0, "maxZ": 12.0}))

    def test_refuses_a_height_range_that_is_not_finite(self) -> None:
        for bad in (float("nan"), float("inf")):
            with self.subTest(bad=bad):
                self.assertIn(
                    "finite", refused(SQUARE, {"minZ": 12.0, "maxZ": bad})
                )

    def test_refuses_a_height_range_off_the_point_cloud(self) -> None:
        for z_range in ({"minZ": 30.0, "maxZ": 40.0}, {"minZ": -5.0, "maxZ": 9.0}):
            with self.subTest(z_range=z_range):
                self.assertIn("does not overlap", refused(SQUARE, z_range))


if __name__ == "__main__":
    unittest.main()
