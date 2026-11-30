from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.datasets import DatasetService
from app.services.las_metadata import LasBounds, LasMetadata
from test_crop_job import REGION, SOURCE, FakeConvert, FakeCrop


TRIANGLE = [[500010.0, 2000010.0], [500050.0, 2000010.0], [500030.0, 2000040.0]]


class CropValidationTest(unittest.TestCase):
    """What the crop endpoint refuses, and that a refusal creates no job or files."""

    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.root = Path(temporary_directory.name).resolve()
        self.crop = FakeCrop()
        settings = Settings(storage_root=self.root, max_upload_bytes=1024 * 1024)
        self.client = TestClient(
            create_app(settings, FakeConvert(), crop_processor=self.crop),
            raise_server_exceptions=False,
        )
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        upload = self.client.post("/api/upload", files={"file": ("survey.las", SOURCE)})
        self.source_id = upload.json()["id"]

    def _post(self, body: object, point_cloud_id: str | None = None, raw=False):
        url = f"/api/pointcloud/{point_cloud_id or self.source_id}/crop"
        if raw:
            return self.client.post(
                url, content=body, headers={"Content-Type": "application/json"}
            )
        return self.client.post(url, json=body)

    def _assert_refused(self, response, status: int, code: str) -> dict:
        self.assertEqual(status, response.status_code, response.text)
        error = response.json()["error"]
        self.assertEqual(code, error["code"])
        self.assertEqual(error["requestId"], response.headers["X-Request-ID"])
        self.assertEqual([], self.crop.calls, "no crop may run after a refusal")
        self.assertEqual([], list(self.client.app.state.job_store._jobs.values()))
        return error

    def _region(self, **overrides: float) -> dict:
        return {"bounds": {**REGION, **overrides}}

    def test_an_empty_region_is_refused(self) -> None:
        for overrides in (
            {"maxX": REGION["minX"]},
            {"maxY": REGION["minY"]},
        ):
            with self.subTest(overrides=overrides):
                error = self._assert_refused(
                    self._post(self._region(**overrides)), 422, "VALIDATION_ERROR"
                )
                self.assertIn("no area", error["details"]["fields"][0]["reason"])
                self.assertEqual(
                    ["body", "bounds"], error["details"]["fields"][0]["location"]
                )

    def test_a_region_outside_the_point_cloud_is_refused(self) -> None:
        for overrides in (
            {"minX": 600000.0, "maxX": 600010.0},
            {"minY": 1000000.0, "maxY": 1000010.0},
            {"minZ": 50.0, "maxZ": 60.0},
            {"minX": 500100.0, "maxX": 500200.0},
        ):
            with self.subTest(overrides=overrides):
                error = self._assert_refused(
                    self._post(self._region(**overrides)), 422, "VALIDATION_ERROR"
                )
                self.assertIn(
                    "does not overlap", error["details"]["fields"][0]["reason"]
                )

    def test_reversed_bounds_are_refused(self) -> None:
        for axis in ("X", "Y", "Z"):
            with self.subTest(axis=axis):
                reversed_axis = {
                    f"min{axis}": REGION[f"max{axis}"],
                    f"max{axis}": REGION[f"min{axis}"],
                }
                error = self._assert_refused(
                    self._post(self._region(**reversed_axis)), 422, "VALIDATION_ERROR"
                )
                self.assertIn(f"min{axis}", error["details"]["fields"][0]["reason"])

    def test_values_that_are_not_finite_numbers_are_refused(self) -> None:
        for value in (
            "NaN",
            "Infinity",
            "-Infinity",
            "1e400",
            "true",
            '"500010"',
            "null",
        ):
            with self.subTest(value=value):
                body = json.dumps({"bounds": REGION}).replace(
                    json.dumps(REGION["minX"]), value, 1
                )
                self._assert_refused(
                    self._post(body, raw=True), 422, "VALIDATION_ERROR"
                )

    def test_incomplete_or_unexpected_fields_are_refused(self) -> None:
        missing = {k: v for k, v in REGION.items() if k != "maxZ"}
        for body in (
            {},
            {"bounds": missing},
            {"bounds": {**REGION, "maxW": 1.0}},
            {"bounds": REGION, "outputFormat": "ply"},
            {"bounds": REGION, "pipeline": [{"type": "filters.crop"}]},
            {"bounds": REGION, "outputFormat": "LAZ"},
        ):
            with self.subTest(body=body):
                self._assert_refused(self._post(body), 422, "VALIDATION_ERROR")

    def _polygon(self, **overrides: object) -> dict:
        return {"polygon": TRIANGLE, "mode": "inside", **overrides}

    def _assert_polygon_refused(self, body: dict, field: str, reason: str) -> None:
        error = self._assert_refused(self._post(body), 422, "VALIDATION_ERROR")
        failure = error["details"]["fields"][0]
        self.assertEqual(["body", field], failure["location"])
        self.assertIn(reason, failure["reason"])

    def test_a_polygon_that_cannot_be_used_is_refused(self) -> None:
        bowtie = [[500010.0, 2000010.0], [500030.0, 2000030.0]] + [
            [500030.0, 2000010.0],
            [500010.0, 2000030.0],
        ]
        far = [[x + 1000.0, y] for x, y in TRIANGLE]
        for polygon, reason in (
            (bowtie, "intersect"),
            ([[500010.0, 2000010.0], [500020.0, 2000020.0], [500030.0, 2000030.0]], "no area"),
            (far, "does not overlap"),
            ([*TRIANGLE[:2], TRIANGLE[0]], "three"),
            ([[500000.0, 2000000.0], [500000.0, 2000000.0], [500010.0, 2000010.0]], "three"),
        ):
            with self.subTest(reason=reason):
                self._assert_polygon_refused(
                    self._polygon(polygon=polygon), "polygon", reason
                )

    def test_a_polygon_off_the_point_cloud_is_refused_in_both_modes(self) -> None:
        far = [[x + 1000.0, y] for x, y in TRIANGLE]
        for mode in ("inside", "outside"):
            with self.subTest(mode=mode):
                self._assert_polygon_refused(
                    self._polygon(polygon=far, mode=mode),
                    "polygon",
                    "does not overlap",
                )

    def test_a_polygon_with_too_few_or_malformed_vertices_is_refused(self) -> None:
        for polygon in (
            [],
            TRIANGLE[:2],
            [*TRIANGLE, [500040.0]],
            [*TRIANGLE, [500040.0, 2000040.0, 12.0]],
            [*TRIANGLE, ["500040", "2000040"]],
            [*TRIANGLE, [True, False]],
            [*TRIANGLE, [None, 1.0]],
            "POLYGON((0 0, 1 0, 1 1, 0 0))",
            {"x": 1},
        ):
            with self.subTest(polygon=polygon):
                self._assert_refused(
                    self._post(self._polygon(polygon=polygon)), 422, "VALIDATION_ERROR"
                )

    def test_polygon_values_that_are_not_finite_numbers_are_refused(self) -> None:
        for value in ("NaN", "Infinity", "-Infinity", "1e400"):
            with self.subTest(value=value):
                body = json.dumps(self._polygon()).replace("500050.0", value, 1)
                self._assert_refused(self._post(body, raw=True), 422, "VALIDATION_ERROR")

    def test_a_polygon_with_too_many_vertices_is_refused(self) -> None:
        polygon = [[500010.0 + i * 0.01, 2000010.0 + (i % 2)] for i in range(1002)]

        self._assert_refused(
            self._post(self._polygon(polygon=polygon)), 422, "VALIDATION_ERROR"
        )

    def test_a_bad_height_range_is_refused(self) -> None:
        for z_range, reason in (
            ({"minZ": 18.0, "maxZ": 12.0}, "minZ"),
            ({"minZ": 30.0, "maxZ": 40.0}, "does not overlap"),
            ({"minZ": 1.0, "maxZ": 5.0}, "does not overlap"),
        ):
            with self.subTest(z_range=z_range):
                self._assert_polygon_refused(
                    self._polygon(zRange=z_range), "zRange", reason
                )

    def test_an_incomplete_or_malformed_height_range_is_refused(self) -> None:
        for z_range in (
            {},
            {"minZ": 12.0},
            {"maxZ": 18.0},
            {"minZ": "12", "maxZ": 18.0},
            {"minZ": 12.0, "maxZ": None},
            {"minZ": 12.0, "maxZ": 18.0, "extra": 1},
            [12.0, 18.0],
        ):
            with self.subTest(z_range=z_range):
                self._assert_refused(
                    self._post(self._polygon(zRange=z_range)), 422, "VALIDATION_ERROR"
                )

    def test_a_height_range_that_is_not_finite_is_refused(self) -> None:
        body = json.dumps(self._polygon(zRange={"minZ": 12.0, "maxZ": 18.0}))

        for value in ("NaN", "Infinity"):
            with self.subTest(value=value):
                self._assert_refused(
                    self._post(body.replace("18.0", value), raw=True),
                    422,
                    "VALIDATION_ERROR",
                )

    def test_exactly_one_region_with_a_mode_for_polygons_is_required(self) -> None:
        for body in (
            {},
            {"bounds": REGION, "polygon": TRIANGLE, "mode": "inside"},
            {"polygon": TRIANGLE},
            {"polygon": TRIANGLE, "mode": None},
            {"polygon": TRIANGLE, "mode": "around"},
            {"polygon": TRIANGLE, "mode": "INSIDE"},
            {"mode": "inside"},
            {"bounds": REGION, "mode": "inside"},
            {"bounds": REGION, "zRange": {"minZ": 12.0, "maxZ": 18.0}},
        ):
            with self.subTest(body=body):
                self._assert_refused(self._post(body), 422, "VALIDATION_ERROR")

    def test_a_polygon_crop_is_accepted_in_either_mode_with_or_without_a_closing_vertex(
        self,
    ) -> None:
        for body in (
            self._polygon(),
            self._polygon(mode="outside"),
            self._polygon(polygon=[*TRIANGLE, TRIANGLE[0]]),
            self._polygon(zRange={"minZ": 12.0, "maxZ": 18.0}),
            self._polygon(zRange={"minZ": 20.0, "maxZ": 25.0}),
        ):
            with self.subTest(body=body):
                response = self._post(body)

                self.assertEqual(202, response.status_code, response.text)

    def test_a_body_that_is_not_json_is_refused(self) -> None:
        self._assert_refused(self._post("not json", raw=True), 422, "VALIDATION_ERROR")

    def test_an_unknown_point_cloud_is_not_found(self) -> None:
        for point_cloud_id in ("pc_missing", "bad.id"):
            with self.subTest(point_cloud_id=point_cloud_id):
                self._assert_refused(
                    self._post({"bounds": REGION}, point_cloud_id), 404, "NOT_FOUND"
                )

    def test_a_point_cloud_whose_file_was_removed_is_gone(self) -> None:
        (self.root / "uploads" / f"{self.source_id}.las").unlink()

        self._assert_refused(self._post({"bounds": REGION}), 410, "GONE")

    def test_a_point_cloud_without_a_file_to_crop_is_a_conflict(self) -> None:
        storage = self.client.app.state.storage
        staging = storage.new_staging_dir("x")
        (staging / "metadata.json").write_text("{}", encoding="utf-8")
        metadata = LasMetadata(
            point_count=5,
            bounds=LasBounds(500000.0, 2000000.0, 10.0, 500100.0, 2000050.0, 20.0),
            crs=None,
        )
        result = DatasetService(storage).create_result(
            self.source_id, "viewer-only.las", metadata, staging
        )

        error = self._assert_refused(
            self._post({"bounds": REGION}, result.id), 409, "CONFLICT"
        )
        self.assertNotIn(str(self.root), json.dumps(error))

    def test_a_region_touching_the_edge_from_inside_is_accepted(self) -> None:
        body = self._region(minX=500000.0, maxX=500001.0, minZ=20.0, maxZ=25.0)

        response = self._post(body)

        self.assertEqual(202, response.status_code, response.text)


if __name__ == "__main__":
    unittest.main()
