from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

from las_fixtures import build_las

from app.processing.pdal_site import finest_scale, op_stages, site_pipeline, translate_pipeline
from app.services.recipe import RecipeError, box_polygon, classes_kept, validate_recipe

SQUARE = [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]]
SQUARE_WKT = "POLYGON((0.0 0.0, 10.0 0.0, 10.0 10.0, 0.0 10.0, 0.0 0.0))"


class SitePipelineTest(unittest.TestCase):
    def test_each_tile_is_cropped_then_merged_then_written_with_scale_and_auto_offset(self) -> None:
        pipeline = site_pipeline(
            [Path("/t/a.las"), Path("/t/b.laz")],
            SQUARE,
            [],
            Path("/o/site.laz"),
            (0.001, 0.01, 0.001),
        )

        self.assertEqual(
            [
                {"type": "readers.las", "filename": "/t/a.las", "tag": "r0"},
                {"type": "filters.crop", "polygon": SQUARE_WKT, "inputs": ["r0"], "tag": "c0"},
                {"type": "readers.las", "filename": "/t/b.laz", "tag": "r1"},
                {"type": "filters.crop", "polygon": SQUARE_WKT, "inputs": ["r1"], "tag": "c1"},
                {"type": "filters.merge", "inputs": ["c0", "c1"], "tag": "merged"},
                {
                    "type": "writers.las",
                    "inputs": ["merged"],
                    "filename": "/o/site.laz",
                    "forward": "all",
                    "scale_x": "0.001",
                    "scale_y": "0.01",
                    "scale_z": "0.001",
                    "offset_x": "auto",
                    "offset_y": "auto",
                    "offset_z": "auto",
                    "compression": True,
                },
            ],
            pipeline,
        )

    def test_a_las_output_is_not_compressed(self) -> None:
        writer = translate_pipeline(Path("/a.laz"), Path("/b.las"), (0.01, 0.01, 0.01))[-1]

        self.assertNotIn("compression", writer)
        self.assertEqual(["r0"], writer["inputs"])

    def test_the_ops_run_in_order_after_the_merge(self) -> None:
        ops = [
            {"type": "classFilter", "keep": [9, 2, 2], "excludeOverlap": False},
            {"type": "polygon", "mode": "inside", "polygon": SQUARE, "zRange": None},
        ]

        pipeline = site_pipeline([Path("/a.las")], SQUARE, ops, Path("/o.las"), (1, 1, 1))

        self.assertEqual(
            [
                ("filters.range", ["merged"], "op0"),
                ("filters.crop", ["op0"], "op1"),
                ("writers.las", ["op1"], None),
            ],
            [(s["type"], s["inputs"], s.get("tag")) for s in pipeline[3:]],
        )
        self.assertEqual("Classification[2:2],Classification[9:9]", pipeline[3]["limits"])

    def test_exclude_overlap_adds_an_overlap_range(self) -> None:
        stages, last = op_stages(
            {"type": "classFilter", "keep": [2], "excludeOverlap": True}, "p", "op0"
        )

        self.assertEqual("op0o", last)
        self.assertEqual(
            {"type": "filters.range", "limits": "Overlap[0:0]", "inputs": ["op0"], "tag": "op0o"},
            stages[1],
        )

    def test_polygon_modes_and_height_ranges(self) -> None:
        z = {"minZ": 1.5, "maxZ": 4.0}
        inside, last = op_stages(
            {"type": "polygon", "mode": "inside", "polygon": SQUARE, "zRange": z}, "p", "t"
        )
        self.assertEqual(["filters.crop", "filters.range"], [s["type"] for s in inside])
        self.assertEqual("Z[1.5:4.0]", inside[1]["limits"])
        self.assertEqual("tz", last)

        outside, last = op_stages(
            {"type": "polygon", "mode": "outside", "polygon": SQUARE, "zRange": None}, "p", "t"
        )
        self.assertEqual(
            [
                {
                    "type": "filters.crop",
                    "polygon": SQUARE_WKT,
                    "outside": True,
                    "inputs": ["p"],
                    "tag": "t",
                }
            ],
            outside,
        )

        branch, last = op_stages(
            {"type": "polygon", "mode": "outside", "polygon": SQUARE, "zRange": z}, "p", "t"
        )
        self.assertEqual("t", last)
        self.assertEqual(
            [
                ("filters.crop", ["p"], "ta", True),
                ("filters.crop", ["p"], "tb", None),
                ("filters.range", ["tb"], "tc", None),
                ("filters.merge", ["ta", "tc"], "t", None),
            ],
            [(s["type"], s["inputs"], s["tag"], s.get("outside")) for s in branch],
        )
        self.assertEqual("Z![1.5:4.0]", branch[2]["limits"])

    def test_a_box_is_a_rotated_polygon_with_its_height_range(self) -> None:
        stages, _ = op_stages(
            {
                "type": "box",
                "center": [10.0, 20.0, 5.0],
                "size": [4.0, 2.0, 6.0],
                "rotationZ": math.pi / 2,
                "mode": "inside",
            },
            "p",
            "t",
        )

        self.assertEqual("Z[2.0:8.0]", stages[1]["limits"])
        self.assertTrue(stages[0]["polygon"].startswith("POLYGON(("))
        corners = box_polygon([10.0, 20.0, 5.0], [4.0, 2.0, 6.0], math.pi / 2)
        expected = [[11.0, 18.0], [11.0, 22.0], [9.0, 22.0], [9.0, 18.0]]
        for got, want in zip(corners, expected):
            self.assertAlmostEqual(want[0], got[0], places=9)
            self.assertAlmostEqual(want[1], got[1], places=9)

    def test_the_finest_scale_per_axis_is_used(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            a, b = Path(directory, "a.las"), Path(directory, "b.las")
            a.write_bytes(build_las(scale=(0.01, 0.001, 0.01)))
            b.write_bytes(build_las(scale=(0.001, 0.01, 0.0025)))

            self.assertEqual((0.001, 0.001, 0.0025), finest_scale([a, b]))


class RecipeTest(unittest.TestCase):
    def test_numbers_are_floats_and_the_recipe_is_returned_whole(self) -> None:
        recipe = {
            "version": 1,
            "ops": [
                {
                    "type": "box",
                    "center": [1, 2, 3],
                    "size": [1, 1, 1],
                    "rotationZ": 0,
                    "mode": "inside",
                },
                {
                    "type": "polygon",
                    "mode": "outside",
                    "polygon": [[0, 0], [1, 0], [0, 1]],
                    "zRange": {"minZ": 0, "maxZ": 0},
                },
            ],
        }

        validated = validate_recipe(recipe)

        self.assertEqual(recipe, validated)
        self.assertIsInstance(validated["ops"][0]["center"][0], float)

    def test_non_finite_numbers_and_bad_shapes_are_refused(self) -> None:
        for recipe, location in (
            ([], []),
            ({"version": True, "ops": []}, ["version"]),
            ({"version": 1, "ops": {}}, ["ops"]),
            ({"version": 1, "ops": [1]}, ["ops", "0"]),
            (
                {
                    "version": 1,
                    "ops": [
                        {
                            "type": "box",
                            "center": [1, 2, float("inf")],
                            "size": [1, 1, 1],
                            "rotationZ": 0,
                            "mode": "inside",
                        }
                    ],
                },
                ["ops", "0", "center", "2"],
            ),
        ):
            with self.subTest(location=location):
                with self.assertRaises(RecipeError) as caught:
                    validate_recipe(recipe)
                self.assertEqual(location, caught.exception.location)

    def test_classes_kept_is_the_intersection_of_the_class_filters(self) -> None:
        self.assertIsNone(classes_kept({"version": 1, "ops": []}))
        self.assertEqual(
            [2, 9],
            classes_kept(
                {
                    "ops": [
                        {"type": "classFilter", "keep": [9, 2, 3], "excludeOverlap": True},
                        {"type": "box"},
                        {"type": "classFilter", "keep": [2, 9, 6], "excludeOverlap": False},
                    ]
                }
            ),
        )


if __name__ == "__main__":
    unittest.main()
