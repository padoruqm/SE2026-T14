from __future__ import annotations

import unittest

from app.services.las_metadata import LasBounds
from app.services.tile_layers import (
    SurveyTile,
    build_survey_layers,
    geometry_for_bounds,
    overlap_fraction,
    survey_label,
)


def _tile(
    tile_id: str,
    name: str,
    bounds: tuple[float, float, float, float],
    year: int,
) -> SurveyTile:
    min_x, min_y, max_x, max_y = bounds
    return SurveyTile(
        id=tile_id,
        name=name,
        crs="EPSG:4326",
        point_count=100,
        size_bytes=200,
        bounds=LasBounds(min_x, min_y, 0, max_x, max_y, 1),
        year=year,
    )


class TileLayersTest(unittest.TestCase):
    def test_builds_densified_wgs84_footprints_and_area(self) -> None:
        geometry = geometry_for_bounds(
            LasBounds(174.0, -37.0, 0, 175.0, -36.0, 1),
            "EPSG:4326",
        )

        self.assertEqual(4 * 16 + 1, len(geometry.wgs84))
        self.assertAlmostEqual(174.0, geometry.wgs84[0][0])
        self.assertGreater(geometry.area_m2, 1_000_000_000)

    def test_overlap_fraction_is_relative_to_the_smaller_tile(self) -> None:
        first = geometry_for_bounds(LasBounds(174.0, -37.0, 0, 175.0, -36.0, 1), "EPSG:4326")
        second = geometry_for_bounds(LasBounds(174.5, -37.0, 0, 175.5, -36.0, 1), "EPSG:4326")

        self.assertAlmostEqual(0.5, overlap_fraction(first, second), delta=0.01)

    def test_groups_by_survey_and_crs_and_selects_the_latest_year(self) -> None:
        old = _tile(
            "old",
            "CL2_BA30_2012_1000_3139.laz",
            (174.0, -37.0, 175.0, -36.0),
            2012,
        )
        new = _tile(
            "new",
            "CL2_BA30_2024_1000_3139.copc.laz",
            (174.0, -37.0, 175.0, -36.0),
            2024,
        )

        layers = build_survey_layers([old, new])

        self.assertEqual(["CL2_BA30", "CL2_BA30"], [layer.label for layer in layers])
        self.assertEqual([False, True], [layer.is_default for layer in layers])
        self.assertNotEqual(layers[0].id, layers[1].id)

    def test_keeps_the_same_survey_name_in_different_crs_separate(self) -> None:
        geographic = _tile("geographic", "Survey_2024.las", (174, -37, 175, -36), 2024)
        projected = SurveyTile(
            id="projected",
            name="Survey_2024.las",
            crs="EPSG:3857",
            point_count=100,
            size_bytes=200,
            bounds=LasBounds(19_400_000, -4_400_000, 0, 19_410_000, -4_390_000, 1),
            year=2024,
        )

        layers = build_survey_layers([geographic, projected])

        self.assertEqual({"EPSG:4326", "EPSG:3857"}, {layer.crs for layer in layers})

    def test_survey_name_drops_grid_coordinates_and_year(self) -> None:
        self.assertEqual("CL2_BA30", survey_label("CL2_BA30_2024_1000_3139.copc.laz"))
        self.assertEqual("CL2_BA30", survey_label("CL2_BA30_1000_3139_2024.las"))
        self.assertEqual("new_tile", survey_label("new_tile_2.laz"))


if __name__ == "__main__":
    unittest.main()
