from __future__ import annotations

import unittest

from site_fixtures import (
    CRS,
    SITE,
    FakeSiteProcessor,
    SiteApiCase,
    to_wgs84,
)

from app.db import connect
from app.processing.errors import ProcessorExecutionError

CLASS_FILTER = {"type": "classFilter", "keep": [2, 3, 4, 5, 6, 9], "excludeOverlap": True}
BOX = {
    "type": "box",
    "center": [300095.0, 6160020.0, 15.0],
    "size": [40.0, 20.0, 9.0],
    "rotationZ": 0.5,
    "mode": "inside",
}
POLYGON = {
    "type": "polygon",
    "mode": "outside",
    "polygon": [[300065.0, 6160020.0], [300095.0, 6160045.0], [300125.0, 6160020.0]],
    "zRange": {"minZ": 12.5, "maxZ": 15.5},
}
FAR = [[x + 50_000.0, y] for x, y in SITE]


def recipe(*ops: dict) -> dict:
    return {"version": 1, "ops": list(ops)}


class SiteCrudTest(SiteApiCase):
    def test_create_returns_the_site_in_the_layer_crs(self) -> None:
        response = self.create_site()

        self.assertEqual(201, response.status_code, response.text)
        site = response.json()
        self.assertEqual(
            {
                "id",
                "projectId",
                "name",
                "layerId",
                "crs",
                "polygon",
                "polygonCrs",
                "status",
                "error",
                "recipe",
                "datasetId",
                "viewerUrl",
                "pointCount",
                "bounds",
                "tileIds",
                "createdBy",
                "createdAt",
                "updatedAt",
                "note",
            },
            set(site),
        )
        self.assertTrue(site["id"].startswith("site_"))
        self.assertEqual(self.project_id, site["projectId"])
        self.assertEqual("Beach", site["name"])
        self.assertEqual(self.tiles[0]["layerId"], site["layerId"])
        self.assertEqual(CRS, site["crs"])
        self.assertEqual("empty", site["status"])
        self.assertEqual({"version": 1, "ops": []}, site["recipe"])
        for key in ("error", "datasetId", "viewerUrl", "pointCount", "bounds"):
            self.assertIsNone(site[key], key)
        self.assertEqual([], site["tileIds"])
        self.assertEqual("alice", site["createdBy"])
        self.assertEqual("2026-12-02T10:00:00.000Z", site["createdAt"])
        self.assertEqual(5, len(site["polygon"]))
        self.assertEqual(site["polygon"][0], site["polygon"][-1])
        for got, sent in zip(site["polygon"], to_wgs84(SITE)):
            self.assertEqual(sent, got)
        self.assertEqual(site["polygonCrs"][0], site["polygonCrs"][-1])
        for got, expected in zip(site["polygonCrs"], SITE):
            self.assertAlmostEqual(expected[0], got[0], delta=1e-6)
            self.assertAlmostEqual(expected[1], got[1], delta=1e-6)

    def test_the_name_is_trimmed_and_a_closing_vertex_is_accepted(self) -> None:
        site = self.new_site("  Rock platform ", [*SITE, SITE[0]])

        self.assertEqual("Rock platform", site["name"])
        self.assertEqual(5, len(site["polygon"]))

    def test_the_site_list_and_one_site_are_open_to_viewers(self) -> None:
        first = self.new_site("A")
        second = self.new_site("B")

        listed = self.vera.get(f"{self.url}/sites")
        one = self.vera.get(f"/api/sites/{second['id']}")

        self.assertEqual(200, listed.status_code)
        self.assertEqual([first["id"], second["id"]], [s["id"] for s in listed.json()])
        self.assertEqual(second, one.json())
        self.assertEqual(404, self.vera.get("/api/sites/site_missing").status_code)
        self.assertEqual(404, self.vera.get("/api/projects/prj_missing/sites").status_code)

    def test_project_counts_are_real(self) -> None:
        self.new_site("A")
        self.new_site("B")

        project = self.vera.get(self.url).json()

        self.assertEqual((4, 2), (project["tileCount"], project["siteCount"]))

    def test_a_site_can_use_another_layer(self) -> None:
        site = self.new_site(layerId=self.other["layerId"])

        self.assertEqual(self.other["layerId"], site["layerId"])
        self.assertEqual(CRS, site["crs"])

    def test_names_are_unique_per_project_ignoring_case(self) -> None:
        self.new_site("Beach")

        response = self.create_site("beach")

        self.assertEqual(409, response.status_code)
        self.assertEqual("CONFLICT", response.json()["error"]["code"])

    def _invalid(self, response, location: list[str]) -> str:  # type: ignore[no-untyped-def]
        self.assertEqual(422, response.status_code, response.text)
        error = response.json()["error"]
        self.assertEqual("VALIDATION_ERROR", error["code"])
        self.assertEqual(location, error["details"]["fields"][0]["location"][: len(location)])
        return error["details"]["fields"][0]["reason"]

    def test_invalid_names_polygons_and_layers_are_refused(self) -> None:
        wgs = to_wgs84(SITE)
        cases = [
            ({"name": "  ", "polygon": wgs}, ["body", "name"]),
            ({"name": "x" * 81, "polygon": wgs}, ["body", "name"]),
            ({"name": "A", "polygon": wgs[:2]}, ["body", "polygon"]),
            ({"name": "A", "polygon": [wgs[0], wgs[2], wgs[1], wgs[3]]}, ["body", "polygon"]),
            (
                {"name": "A", "polygon": [[200.0, 0.0], [201.0, 0.0], [201.0, 1.0]]},
                ["body", "polygon"],
            ),
            ({"name": "A", "polygon": [[1, 2], [True, 3], [4, 5]]}, ["body", "polygon"]),
            ({"name": "A", "polygon": wgs, "layerId": "layer_missing"}, ["body", "layerId"]),
            ({"name": "A", "polygon": wgs, "extra": 1}, ["body", "extra"]),
        ]
        for body, location in cases:
            with self.subTest(body=body):
                self._invalid(self.alice.post(f"{self.url}/sites", json=body), location)
        self.assertEqual([], self.vera.get(f"{self.url}/sites").json())

    def test_a_polygon_off_the_layer_tiles_is_refused_with_a_clear_message(self) -> None:
        reason = self._invalid(self.create_site(ring=FAR), ["body", "polygon"])

        self.assertIn("does not overlap any tile", reason)
        self.assertIn("Grid", reason)

    def test_a_project_without_tiles_cannot_have_sites(self) -> None:
        empty = self.alice.post("/api/projects", json={"name": "Empty"}).json()
        self.alice.post(f"/api/projects/{empty['id']}/lock")

        response = self.alice.post(
            f"/api/projects/{empty['id']}/sites",
            json={"name": "A", "polygon": to_wgs84(SITE)},
        )

        self._invalid(response, ["body", "polygon"])

    def test_footprints_carry_the_sites(self) -> None:
        site = self.new_site()

        features = self.vera.get(f"{self.url}/footprints").json()["features"]

        sites = [f for f in features if f["properties"]["kind"] == "site"]
        self.assertEqual(1, len(sites))
        self.assertEqual(
            {
                "kind": "site",
                "id": site["id"],
                "name": "Beach",
                "status": "empty",
                "layerId": site["layerId"],
                "pointCount": None,
            },
            sites[0]["properties"],
        )
        self.assertEqual([site["polygon"]], sites[0]["geometry"]["coordinates"])

    def test_rename_keeps_the_status_and_checks_uniqueness(self) -> None:
        self.new_site("Other")
        site = self.new_site()
        self.clock.advance(5)

        renamed = self.patch(site["id"], name="Bay")
        taken = self.patch(site["id"], name="OTHER")

        self.assertEqual(200, renamed.status_code, renamed.text)
        self.assertEqual(("Bay", "empty"), (renamed.json()["name"], renamed.json()["status"]))
        self.assertEqual("2026-12-02T10:00:05.000Z", renamed.json()["updatedAt"])
        self.assertEqual(409, taken.status_code)
        self.assertEqual("Bay", self.site(site["id"])["name"])

    def test_a_valid_recipe_is_stored_and_an_empty_site_stays_empty(self) -> None:
        site = self.new_site()
        body = recipe(CLASS_FILTER, BOX, POLYGON)

        response = self.patch(site["id"], recipe=body)

        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual(body, response.json()["recipe"])
        self.assertEqual("empty", response.json()["status"])
        self.assertEqual(body, self.site(site["id"])["recipe"])

    def test_invalid_recipes_are_refused_with_the_field_path(self) -> None:
        site = self.new_site()
        bad_box = {**BOX, "size": [40.0, 0.0, 9.0]}
        crossing = {
            **POLYGON,
            "polygon": [[0.0, 0.0], [10.0, 10.0], [10.0, 0.0], [0.0, 10.0]],
        }
        cases = [
            ({"version": 2, "ops": []}, ["body", "recipe", "version"]),
            ({"version": 1}, ["body", "recipe", "ops"]),
            ({"version": 1, "ops": [], "x": 1}, ["body", "recipe", "x"]),
            (recipe({**CLASS_FILTER, "keep": []}), ["body", "recipe", "ops", "0", "keep"]),
            (
                recipe({**CLASS_FILTER, "keep": [2, 256]}),
                ["body", "recipe", "ops", "0", "keep", "1"],
            ),
            (recipe({**CLASS_FILTER, "keep": [True]}), ["body", "recipe", "ops", "0", "keep", "0"]),
            (recipe({**CLASS_FILTER, "keep": [2.5]}), ["body", "recipe", "ops", "0", "keep", "0"]),
            (
                recipe({**CLASS_FILTER, "excludeOverlap": "yes"}),
                ["body", "recipe", "ops", "0", "excludeOverlap"],
            ),
            (recipe(CLASS_FILTER, bad_box), ["body", "recipe", "ops", "1", "size", "1"]),
            (recipe({**BOX, "mode": "outside"}), ["body", "recipe", "ops", "0", "mode"]),
            (recipe({**BOX, "rotationZ": "1"}), ["body", "recipe", "ops", "0", "rotationZ"]),
            (recipe({**BOX, "center": [1.0, 2.0]}), ["body", "recipe", "ops", "0", "center"]),
            (recipe(crossing), ["body", "recipe", "ops", "0", "polygon"]),
            (
                recipe({**POLYGON, "polygon": [[0.0, 0.0], [1.0, 1.0]]}),
                ["body", "recipe", "ops", "0", "polygon"],
            ),
            (
                recipe({**POLYGON, "zRange": {"minZ": 5.0, "maxZ": 1.0}}),
                ["body", "recipe", "ops", "0", "zRange"],
            ),
            (recipe({**POLYGON, "mode": "both"}), ["body", "recipe", "ops", "0", "mode"]),
            (
                recipe({k: v for k, v in POLYGON.items() if k != "zRange"}),
                ["body", "recipe", "ops", "0", "zRange"],
            ),
            (recipe({**POLYGON, "color": "red"}), ["body", "recipe", "ops", "0", "color"]),
            (recipe({"type": "sphere"}), ["body", "recipe", "ops", "0", "type"]),
            (recipe(*[CLASS_FILTER] * 51), ["body", "recipe", "ops"]),
        ]
        for body, location in cases:
            with self.subTest(location=location):
                self._invalid(self.patch(site["id"], recipe=body), location)
        self.assertEqual({"version": 1, "ops": []}, self.site(site["id"])["recipe"])

    def test_fifty_ops_are_accepted(self) -> None:
        site = self.new_site()

        response = self.patch(site["id"], recipe=recipe(*[CLASS_FILTER] * 50))

        self.assertEqual(200, response.status_code, response.text)

    def test_a_new_polygon_is_validated_and_stored(self) -> None:
        site = self.new_site()
        smaller = [[x, y] for x, y in SITE[:3]]

        moved = self.patch(site["id"], polygon=to_wgs84(smaller))
        refused = self.patch(site["id"], polygon=to_wgs84(FAR))

        self.assertEqual(200, moved.status_code, moved.text)
        self.assertEqual(4, len(moved.json()["polygonCrs"]))
        self.assertEqual(422, refused.status_code)
        self.assertEqual(4, len(self.site(site["id"])["polygonCrs"]))


class SiteAccessTest(SiteApiCase):
    def test_viewers_get_403_on_every_write(self) -> None:
        site = self.new_site()
        calls = [
            ("post", f"{self.url}/sites", {"name": "V", "polygon": to_wgs84(SITE)}),
            ("patch", f"/api/sites/{site['id']}", {"name": "V"}),
            ("delete", f"/api/sites/{site['id']}", None),
            ("post", f"/api/sites/{site['id']}/build", None),
            ("post", f"/api/sites/{site['id']}/exports", {"format": "laz"}),
        ]
        for method, url, body in calls:
            with self.subTest(method=method, url=url):
                kwargs = {"json": body} if body is not None else {}
                response = self.vera.request(method.upper(), url, **kwargs)
                self.assertEqual(403, response.status_code)
                self.assertEqual("FORBIDDEN", response.json()["error"]["code"])

    def test_an_editor_without_the_lock_gets_409_locked(self) -> None:
        site = self.new_site()
        calls = [
            ("post", f"{self.url}/sites", {"name": "B", "polygon": to_wgs84(SITE)}),
            ("patch", f"/api/sites/{site['id']}", {"name": "B"}),
            ("delete", f"/api/sites/{site['id']}", None),
            ("post", f"/api/sites/{site['id']}/build", None),
            ("post", f"/api/sites/{site['id']}/exports", {"format": "laz"}),
        ]
        for method, url, body in calls:
            with self.subTest(method=method, url=url):
                kwargs = {"json": body} if body is not None else {}
                response = self.bob.request(method.upper(), url, **kwargs)
                self.assertEqual(409, response.status_code)
                self.assertEqual("LOCKED", response.json()["error"]["code"])
                self.assertEqual("alice", response.json()["error"]["details"]["heldBy"])
        self.assertEqual(["Beach"], [s["name"] for s in self.vera.get(f"{self.url}/sites").json()])

    def test_writes_to_an_unknown_site_are_404(self) -> None:
        self.assertEqual(404, self.patch("site_missing", name="X").status_code)
        self.assertEqual(404, self.alice.delete("/api/sites/site_missing").status_code)
        self.assertEqual(404, self.alice.post("/api/sites/site_missing/build").status_code)


class SiteBuildJobTest(SiteApiCase):
    def test_a_build_uses_the_intersecting_tiles_of_the_site_layer_only(self) -> None:
        site = self.new_site()
        self.patch(site["id"], recipe=recipe(CLASS_FILTER))

        job = self.build(site["id"])

        self.assertEqual("succeeded", job["state"], job)
        built = self.site(site["id"])
        self.assertEqual("ready", built["status"])
        self.assertEqual(job["resultId"], built["datasetId"])
        self.assertEqual(
            f"/api/pointcloud/{built['datasetId']}/viewer/metadata.json", built["viewerUrl"]
        )
        self.assertEqual(200, self.vera.get(built["viewerUrl"]).status_code)
        self.assertEqual(30, built["pointCount"])
        self.assertEqual([self.tiles[0]["id"], self.tiles[1]["id"]], built["tileIds"])
        inputs, polygon, ops = self.pdal.builds[0]
        self.assertEqual(
            [f"{self.tiles[0]['id']}.las", f"{self.tiles[1]['id']}.las"],
            [path.name for path in inputs],
        )
        self.assertEqual(built["polygonCrs"], polygon)
        self.assertEqual([CLASS_FILTER], ops)
        dataset = self.vera.get(f"/api/pointcloud/{built['datasetId']}").json()
        self.assertEqual("Beach.laz", dataset["filename"])
        self.assertIsNone(dataset["sourceId"])
        footprint = [
            f["properties"]
            for f in self.vera.get(f"{self.url}/footprints").json()["features"]
            if f["properties"]["kind"] == "site"
        ]
        self.assertEqual(("ready", 30), (footprint[0]["status"], footprint[0]["pointCount"]))

    def test_changing_the_recipe_or_polygon_of_a_built_site_makes_it_stale(self) -> None:
        site = self.new_site()
        self.build(site["id"])
        dataset_id = self.site(site["id"])["datasetId"]

        stale = self.patch(site["id"], recipe=recipe(CLASS_FILTER)).json()
        self.assertEqual(("stale", dataset_id), (stale["status"], stale["datasetId"]))
        self.assertEqual(200, self.vera.get(stale["viewerUrl"]).status_code)

        self.build(site["id"])
        self.assertEqual("ready", self.site(site["id"])["status"])
        same = self.patch(site["id"], recipe=recipe(CLASS_FILTER), name="Renamed").json()
        self.assertEqual("ready", same["status"])
        moved = self.patch(site["id"], polygon=to_wgs84(SITE[:3])).json()
        self.assertEqual("stale", moved["status"])

    def test_a_rebuild_replaces_and_deletes_the_previous_dataset(self) -> None:
        site = self.new_site()
        first = self.build(site["id"])["resultId"]

        second = self.build(site["id"])["resultId"]

        self.assertNotEqual(first, second)
        self.assertEqual(second, self.site(site["id"])["datasetId"])
        self.assertEqual(404, self.vera.get(f"/api/pointcloud/{first}").status_code)
        self.assertFalse((self.root / "converted" / first).exists())
        self.assertEqual(
            [f"{second}.laz"], sorted(p.name for p in (self.root / "uploads").iterdir())
        )

    def test_a_failed_build_keeps_the_previous_dataset(self) -> None:
        site = self.new_site()
        dataset_id = self.build(site["id"])["resultId"]
        self.pdal.error = ProcessorExecutionError("boom", return_code=1, stderr="tail")

        job = self.build(site["id"])

        self.assertEqual("failed", job["state"])
        self.assertEqual("INTERNAL_ERROR", job["error"]["code"])
        failed = self.site(site["id"])
        self.assertEqual("failed", failed["status"])
        self.assertEqual("The PDAL step failed", failed["error"])
        self.assertEqual(dataset_id, failed["datasetId"])
        self.assertEqual(200, self.vera.get(failed["viewerUrl"]).status_code)

    def test_an_empty_result_fails_the_site(self) -> None:
        site = self.new_site()
        self.pdal.point_count = 0

        job = self.build(site["id"])

        self.assertEqual(("failed", "EMPTY_RESULT"), (job["state"], job["error"]["code"]))
        failed = self.site(site["id"])
        self.assertEqual(("failed", None), (failed["status"], failed["datasetId"]))
        self.assertEqual("The site and its recipe keep no points", failed["error"])
        self.assertFalse(
            (self.root / "uploads").exists() and any((self.root / "uploads").iterdir())
        )

    def test_deleting_a_site_deletes_its_dataset(self) -> None:
        site = self.new_site()
        dataset_id = self.build(site["id"])["resultId"]

        response = self.alice.delete(f"/api/sites/{site['id']}")

        self.assertEqual(204, response.status_code)
        self.assertEqual(404, self.vera.get(f"/api/sites/{site['id']}").status_code)
        self.assertEqual(404, self.vera.get(f"/api/pointcloud/{dataset_id}").status_code)
        kinds = [
            f["properties"]["kind"]
            for f in self.vera.get(f"{self.url}/footprints").json()["features"]
        ]
        self.assertNotIn("site", kinds)

    def test_deleting_the_project_deletes_its_sites_and_their_datasets(self) -> None:
        site = self.new_site()
        dataset_id = self.build(site["id"])["resultId"]

        self.assertEqual(204, self.alice.delete(self.url).status_code)

        self.assertEqual(404, self.vera.get(f"/api/sites/{site['id']}").status_code)
        self.assertEqual(404, self.vera.get(f"/api/pointcloud/{dataset_id}").status_code)

    def test_deleting_a_tile_a_site_was_built_from_makes_it_stale(self) -> None:
        site = self.new_site()
        self.build(site["id"])
        self.assertEqual("ready", self.site(site["id"])["status"])

        self.assertEqual(
            204, self.alice.delete(f"{self.url}/tiles/{self.tiles[0]['id']}").status_code
        )

        self.assertEqual("stale", self.site(site["id"])["status"])

    def test_a_site_dataset_cannot_be_deleted_through_the_point_cloud_route(self) -> None:
        site = self.new_site()
        dataset_id = self.build(site["id"])["resultId"]

        response = self.alice.delete(f"/api/pointcloud/{dataset_id}")

        self.assertEqual(409, response.status_code, response.text)
        self.assertEqual("CONFLICT", response.json()["error"]["code"])
        self.assertEqual(200, self.vera.get(f"/api/pointcloud/{dataset_id}").status_code)

    def test_a_layer_that_lost_its_first_tile_is_found_again(self) -> None:
        site = self.new_site()
        self.build(site["id"])
        self.assertEqual(
            204, self.alice.delete(f"{self.url}/tiles/{self.tiles[0]['id']}").status_code
        )

        job = self.build(site["id"])

        self.assertEqual("succeeded", job["state"], job)
        rebuilt = self.site(site["id"])
        self.assertEqual([self.tiles[1]["id"]], rebuilt["tileIds"])
        self.assertEqual(self.tiles[1]["layerId"], self.tiles[0]["layerId"])
        current = self.vera.get(f"{self.url}/tiles").json()
        self.assertEqual(
            {t["layerId"] for t in current if t["id"] == self.tiles[1]["id"]},
            {rebuilt["layerId"]},
        )
        self.assertNotEqual(self.tiles[0]["layerId"], rebuilt["layerId"])


class SiteAnnotationTest(SiteApiCase):
    def annotate(self, **body):  # type: ignore[no-untyped-def]
        return self.alice.post(
            f"{self.url}/annotations", json={"title": "Rock", "lon": 150.86, "lat": -34.67, **body}
        )

    def test_an_annotation_site_must_belong_to_the_project(self) -> None:
        site = self.new_site()

        mine = self.annotate(siteId=site["id"])
        self.assertEqual(201, mine.status_code, mine.text)
        self.assertEqual(site["id"], mine.json()["siteId"])
        missing = self.annotate(siteId="site_missing")
        self.assertEqual(422, missing.status_code, missing.text)
        self.assertEqual(
            ["body", "siteId"], missing.json()["error"]["details"]["fields"][0]["location"]
        )

    def test_deleting_a_site_keeps_its_annotations_without_the_site(self) -> None:
        site = self.new_site()
        annotation = self.annotate(siteId=site["id"]).json()

        self.assertEqual(204, self.alice.delete(f"/api/sites/{site['id']}").status_code)

        kept = self.vera.get(f"{self.url}/annotations").json()
        self.assertEqual([annotation["id"]], [a["id"] for a in kept])
        self.assertIsNone(kept[0]["siteId"])


class SiteBusyTest(SiteApiCase):
    def make_site_processor(self) -> FakeSiteProcessor:
        return FakeSiteProcessor(hold=True)

    def test_a_running_build_blocks_builds_exports_and_deletes(self) -> None:
        site = self.new_site()
        started = self.alice.post(f"/api/sites/{site['id']}/build")
        self.assertEqual(202, started.status_code)
        self.assertTrue(self.pdal.started.wait(5))

        self.assertEqual("building", self.site(site["id"])["status"])
        for method, url, body in (
            ("POST", f"/api/sites/{site['id']}/build", None),
            ("POST", f"/api/sites/{site['id']}/exports", {"format": "laz"}),
            ("DELETE", f"/api/sites/{site['id']}", None),
            ("DELETE", self.url, None),
            ("DELETE", f"{self.url}/tiles/{self.tiles[0]['id']}", None),
        ):
            with self.subTest(method=method, url=url):
                kwargs = {"json": body} if body is not None else {}
                response = self.alice.request(method, url, **kwargs)
                self.assertEqual(409, response.status_code, response.text)
                self.assertEqual("CONFLICT", response.json()["error"]["code"])

        changed = self.patch(site["id"], recipe=recipe(CLASS_FILTER)).json()
        self.assertEqual("building", changed["status"])
        self.pdal.release.set()
        self.assertEqual("succeeded", self.wait(started.json()["id"])["state"])
        # The recipe changed while building: the new dataset is already stale.
        self.assertEqual("stale", self.site(site["id"])["status"])


class SiteStartupTest(SiteApiCase):
    def test_a_site_left_building_is_failed_interrupted_on_startup(self) -> None:
        site = self.new_site()
        db = connect(self.root / "app.db")
        self.addCleanup(db.close)
        db.execute("UPDATE sites SET status = 'building' WHERE id = ?", (site["id"],))

        self.make_app()

        restarted = self.site(site["id"])
        self.assertEqual(("failed", "interrupted"), (restarted["status"], restarted["error"]))


if __name__ == "__main__":
    unittest.main()
