from __future__ import annotations

import unittest

from app.services.footprints import overlap_fraction
from app.services.tile_layers import (
    NEW_LAYER_OVERLAP,
    LayerTile,
    default_layer,
    derive_layers,
    survey_key,
)

KIAMA = "Kiama201103-LID1-C3-AHD"


def square(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


def layers_of(tiles: list[tuple[str, str, str, list[list[float]]]]):
    """tiles: (id, crs, key, footprint) in upload order."""
    overlaps: dict[str, dict[str, float]] = {tile[0]: {} for tile in tiles}
    for a in tiles:
        for b in tiles:
            if a[0] != b[0]:
                overlaps[a[0]][b[0]] = overlap_fraction(a[3], b[3])
    return derive_layers([LayerTile(t[0], t[1], t[2]) for t in tiles], overlaps)


class SurveyKeyTest(unittest.TestCase):
    def test_tile_codes_after_the_survey_name_are_dropped(self) -> None:
        cases = {
            "Kiama201103-LID1-C3-AHD_3026160_56_0002_0002.laz": KIAMA,
            "KiamaCo2018-C3-AHD_3036160_56_0001_0001.laz": "KiamaCo2018-C3-AHD",
            "CL2_BA30_2024_1000_2837.copc.laz": "CL2_BA30",
            "CL3_BA30_2016_2018_1000_2837.LAZ": "CL3_BA30",
            "survey.las": "survey",
            "Sydney_North_2013.laz": "Sydney_North",
        }
        for name, key in cases.items():
            with self.subTest(name=name):
                self.assertEqual(key, survey_key(name, "EPSG:28356", 2020))

    def test_a_name_of_only_tile_codes_uses_the_crs_and_the_header_year(self) -> None:
        self.assertEqual("EPSG:28356-2013", survey_key("3026160_56_0002.laz", "EPSG:28356", 2013))
        self.assertEqual("EPSG:2193-unknown", survey_key("1000_2837.copc.laz", "EPSG:2193", None))


class DeriveLayersTest(unittest.TestCase):
    def test_adjacent_tiles_of_one_survey_form_one_layer(self) -> None:
        layers = layers_of(
            [
                ("tile_a", "EPSG:28356", KIAMA, square(0, 0, 2, 2)),
                ("tile_b", "EPSG:28356", KIAMA, square(2, 0, 4, 2)),
                ("tile_c", "EPSG:28356", KIAMA, square(0, 2, 2, 4)),
            ]
        )

        self.assertEqual(1, len(layers))
        self.assertEqual(("tile_a", "tile_b", "tile_c"), layers[0].tile_ids)
        self.assertEqual(KIAMA, layers[0].label)
        self.assertEqual("layer_a", layers[0].id)

    def test_two_surveys_with_different_keys_overlapping_90_percent_are_two_layers(self) -> None:
        layers = layers_of(
            [
                ("tile_a", "EPSG:28356", "Survey2011", square(0, 0, 10, 10)),
                ("tile_b", "EPSG:28356", "Survey2018", square(1, 0, 11, 10)),
            ]
        )

        self.assertEqual(["Survey2011", "Survey2018"], [layer.label for layer in layers])
        self.assertEqual([("tile_a",), ("tile_b",)], [layer.tile_ids for layer in layers])

    def test_the_same_key_with_90_percent_overlap_starts_a_second_layer(self) -> None:
        layers = layers_of(
            [
                ("tile_a", "EPSG:28356", KIAMA, square(0, 0, 10, 10)),
                ("tile_b", "EPSG:28356", KIAMA, square(1, 0, 11, 10)),
            ]
        )

        self.assertEqual([KIAMA, f"{KIAMA} #2"], [layer.label for layer in layers])

    def test_a_small_overlap_of_the_same_key_still_joins(self) -> None:
        assert NEW_LAYER_OVERLAP == 0.20
        joins = layers_of(
            [
                ("tile_a", "EPSG:28356", KIAMA, square(0, 0, 10, 10)),
                ("tile_b", "EPSG:28356", KIAMA, square(8.5, 0, 18.5, 10)),  # 15%
            ]
        )
        splits = layers_of(
            [
                ("tile_a", "EPSG:28356", KIAMA, square(0, 0, 10, 10)),
                ("tile_b", "EPSG:28356", KIAMA, square(7.5, 0, 17.5, 10)),  # 25%
            ]
        )

        self.assertEqual(1, len(joins))
        self.assertEqual(2, len(splits))

    def test_the_same_key_in_another_crs_is_another_layer(self) -> None:
        layers = layers_of(
            [
                ("tile_a", "EPSG:28356", KIAMA, square(0, 0, 2, 2)),
                ("tile_b", "EPSG:7856", KIAMA, square(2, 0, 4, 2)),
            ]
        )

        self.assertEqual([KIAMA, f"{KIAMA} #2"], [layer.label for layer in layers])
        self.assertEqual(["EPSG:28356", "EPSG:7856"], [layer.crs for layer in layers])

    def test_a_later_tile_joins_the_first_layer_it_does_not_clash_with(self) -> None:
        layers = layers_of(
            [
                ("tile_a", "EPSG:28356", KIAMA, square(0, 0, 10, 10)),
                ("tile_b", "EPSG:28356", KIAMA, square(0, 0, 10, 10)),  # duplicate: layer 2
                ("tile_c", "EPSG:28356", KIAMA, square(10, 0, 20, 10)),  # next to a
            ]
        )

        self.assertEqual([("tile_a", "tile_c"), ("tile_b",)], [layer.tile_ids for layer in layers])

    def test_deleting_a_tile_derives_the_layers_again(self) -> None:
        tiles = [
            ("tile_a", "EPSG:28356", KIAMA, square(0, 0, 10, 10)),
            ("tile_b", "EPSG:28356", KIAMA, square(1, 0, 11, 10)),
            ("tile_c", "EPSG:28356", KIAMA, square(10, 0, 20, 10)),
        ]
        before = layers_of(tiles)

        after = layers_of([t for t in tiles if t[0] != "tile_a"])

        self.assertEqual(2, len(before))
        # Without tile_a, tile_b (1..11) and tile_c (10..20) overlap by 10%: one layer.
        self.assertEqual(1, len(after))
        self.assertEqual(KIAMA, after[0].label)
        self.assertEqual("layer_b", after[0].id)

    def test_no_tiles_no_layers(self) -> None:
        self.assertEqual([], derive_layers([], {}))
        self.assertIsNone(default_layer([], {}, {}))


class DefaultLayerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.layers = layers_of(
            [
                ("tile_a", "EPSG:28356", "Big", square(0, 0, 2, 2)),
                ("tile_b", "EPSG:28356", "Big", square(2, 0, 4, 2)),
                ("tile_c", "EPSG:28356", "Small", square(0, 0, 1, 1)),
            ]
        )

    def test_the_largest_total_area_wins(self) -> None:
        area = {"tile_a": 4.0, "tile_b": 4.0, "tile_c": 1.0}
        points = {"tile_a": 1, "tile_b": 1, "tile_c": 1000}

        self.assertEqual("Big", default_layer(self.layers, area, points).label)

    def test_equal_areas_are_decided_by_point_count_then_order(self) -> None:
        area = {"tile_a": 1.0, "tile_b": 1.0, "tile_c": 2.0}

        more_in_small = default_layer(self.layers, area, {"tile_a": 1, "tile_b": 1, "tile_c": 5})
        equal = default_layer(self.layers, area, {"tile_a": 1, "tile_b": 1, "tile_c": 2})

        self.assertEqual("Small", more_in_small.label)
        self.assertEqual("Big", equal.label)

    def test_areas_within_a_tenth_of_a_percent_are_a_tie(self) -> None:
        area = {"tile_a": 2.0, "tile_b": 2.0, "tile_c": 4.000001}

        winner = default_layer(self.layers, area, {"tile_a": 1, "tile_b": 1, "tile_c": 99})
        clear = default_layer(
            self.layers, {**area, "tile_c": 4.1}, {"tile_a": 1000, "tile_b": 1000, "tile_c": 1}
        )

        self.assertEqual("Small", winner.label)  # tile_c's layer has the points
        self.assertEqual("Small", clear.label)  # 4.1 beats 4.0 by more than the tie


if __name__ == "__main__":
    unittest.main()
