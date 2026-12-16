from __future__ import annotations

import io
import unittest
import zipfile

from site_fixtures import SITE, SiteApiCase, to_wgs84

from app.db import connect
from app.services.exports import layer_label

CLASS_FILTER = {"type": "classFilter", "keep": [2, 9], "excludeOverlap": True}


class ExportsApiTest(SiteApiCase):
    def setUp(self) -> None:
        super().setUp()
        self.site_id = self.new_site("Rock Platform #1")["id"]
        self.patch(self.site_id, recipe={"version": 1, "ops": [CLASS_FILTER]})
        self.assertEqual("succeeded", self.build(self.site_id)["state"])
        self.dataset_id = self.site(self.site_id)["datasetId"]

    def _dataset_file(self):  # type: ignore[no-untyped-def]
        return next((self.root / "uploads").glob(f"{self.dataset_id}.*"))

    def _export_file(self, export: dict):  # type: ignore[no-untyped-def]
        return self.root / "exports" / f"{export['id']}.{export['format']}"

    def _new_export(self, fmt: str = "laz", **body) -> dict:  # type: ignore[no-untyped-def]
        job = self.export(self.site_id, fmt, **body)
        self.assertEqual("succeeded", job["state"], job)
        return self.vera.get(f"/api/exports/{job['resultId']}").json()

    def test_a_laz_export_is_a_copy_of_the_site_dataset_with_its_metadata(self) -> None:
        export = self._new_export(note="  first pass ")

        site = self.site(self.site_id)
        self.assertEqual(
            {
                "id": export["id"],
                "projectId": self.project_id,
                "projectName": "Kiama 2011",
                "siteId": self.site_id,
                "siteName": "Rock Platform #1",
                "filename": "Kiama-2011_Rock-Platform-1_20261202-100000.laz",
                "format": "laz",
                "sizeBytes": self._dataset_file().stat().st_size,
                "pointCount": 30,
                "bounds": site["bounds"],
                "crs": "EPSG:28356",
                "classesKept": [2, 9],
                "recipe": {"version": 1, "ops": [CLASS_FILTER]},
                "note": "first pass",
                "hidden": False,
                "createdBy": "alice",
                "createdAt": "2026-12-02T10:00:00.000Z",
                "downloadUrl": f"/api/exports/{export['id']}/download",
                "polygon": site["polygon"],
                "polygonCrs": site["polygonCrs"],
                "layerId": site["layerId"],
                "layerLabel": "Grid",
                "extentSource": "export",
                "siteDeleted": False,
                "projectDeleted": False,
                "viewerUrl": None,
            },
            export,
        )
        self.assertTrue(export["id"].startswith("exp_"))
        stored = self._export_file(export)
        self.assertEqual(self._dataset_file().read_bytes(), stored.read_bytes())
        self.assertFalse(stored.samefile(self._dataset_file()))
        self.assertEqual(1, stored.stat().st_nlink)

    def test_a_las_export_is_converted(self) -> None:
        export = self._new_export("las")

        self.assertEqual("las", export["format"])
        self.assertTrue(export["filename"].endswith(".las"))
        self.assertEqual(30, export["pointCount"])
        self.assertTrue(self._export_file(export).is_file())

    def test_the_download_is_an_attachment_with_range_support(self) -> None:
        export = self._new_export()
        content = self._export_file(export).read_bytes()

        full = self.vera.get(export["downloadUrl"])
        part = self.vera.get(export["downloadUrl"], headers={"Range": "bytes=0-3"})

        self.assertEqual(200, full.status_code)
        self.assertEqual(content, full.content)
        self.assertEqual("application/octet-stream", full.headers["content-type"])
        self.assertEqual(
            'attachment; filename="Kiama-2011_Rock-Platform-1_20261202-100000.laz"',
            full.headers["content-disposition"],
        )
        self.assertEqual(206, part.status_code)
        self.assertEqual(b"LASF", part.content)
        self.assertEqual(f"bytes 0-3/{len(content)}", part.headers["content-range"])

    def test_several_exports_download_as_one_stored_zip(self) -> None:
        first = self._new_export()
        second = self._new_export("las")

        response = self.vera.get(
            f"/api/exports/archive?ids={first['id']},{second['id']},{first['id']}"
        )

        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual("application/zip", response.headers["content-type"])
        archive = zipfile.ZipFile(io.BytesIO(response.content))
        self.assertEqual(
            sorted([first["filename"], second["filename"]]), sorted(archive.namelist())
        )
        self.assertEqual(self._export_file(first).read_bytes(), archive.read(first["filename"]))
        self.assertTrue(all(i.compress_type == zipfile.ZIP_STORED for i in archive.infolist()))
        self.assertEqual(404, self.vera.get("/api/exports/archive?ids=exp_missing").status_code)
        self.assertEqual(422, self.vera.get("/api/exports/archive?ids=,").status_code)

    def test_exports_need_a_ready_site(self) -> None:
        self.patch(self.site_id, recipe={"version": 1, "ops": []})
        stale = self.alice.post(f"/api/sites/{self.site_id}/exports", json={"format": "laz"})
        empty_site = self.new_site("Empty")
        empty = self.alice.post(f"/api/sites/{empty_site['id']}/exports", json={"format": "las"})

        for response in (stale, empty):
            self.assertEqual(409, response.status_code)
            self.assertEqual("CONFLICT", response.json()["error"]["code"])
            self.assertEqual(
                "Rebuild the site before exporting", response.json()["error"]["message"]
            )

    def test_the_export_body_is_validated(self) -> None:
        for body in (
            {},
            {"format": "e57"},
            {"format": "laz", "x": 1},
            {"format": "laz", "note": 3},
        ):
            with self.subTest(body=body):
                response = self.alice.post(f"/api/sites/{self.site_id}/exports", json=body)
                self.assertEqual(422, response.status_code)

    def test_the_list_filters_by_project_and_site_newest_first(self) -> None:
        first = self._new_export()
        self.clock.advance(1)
        second = self._new_export("las")

        everything = self.vera.get("/api/exports").json()
        by_project = self.vera.get(f"/api/exports?projectId={self.project_id}").json()
        by_site = self.vera.get(f"/api/exports?siteId={self.site_id}").json()
        other = self.vera.get("/api/exports?projectId=prj_other").json()

        self.assertEqual([second["id"], first["id"]], [e["id"] for e in everything])
        self.assertEqual(everything, by_project)
        self.assertEqual(everything, by_site)
        self.assertEqual([], other)

    def test_hidden_exports_are_only_listed_for_editors_who_ask(self) -> None:
        shown = self._new_export()
        hidden = self._new_export()

        response = self.alice.patch(f"/api/exports/{hidden['id']}", json={"hidden": True})

        self.assertEqual(200, response.status_code, response.text)
        self.assertTrue(response.json()["hidden"])
        ids = lambda client, query="": [e["id"] for e in client.get(f"/api/exports{query}").json()]  # noqa: E731
        self.assertEqual([shown["id"]], ids(self.alice))
        self.assertEqual({shown["id"], hidden["id"]}, set(ids(self.alice, "?includeHidden=true")))
        self.assertEqual([shown["id"]], ids(self.vera, "?includeHidden=true"))
        self.assertEqual(404, self.vera.get(f"/api/exports/{hidden['id']}").status_code)
        self.assertEqual(404, self.vera.get(hidden["downloadUrl"]).status_code)
        self.assertEqual(200, self.alice.get(hidden["downloadUrl"]).status_code)
        self.alice.patch(f"/api/exports/{hidden['id']}", json={"hidden": False})
        self.assertEqual(200, self.vera.get(f"/api/exports/{hidden['id']}").status_code)

    def test_project_stats_count_only_exports_that_are_not_hidden(self) -> None:
        export = self._new_export()
        project_url = f"/api/projects/{self.project_id}"

        self.assertEqual(1, self.alice.get(project_url).json()["stats"]["exportCount"])
        self.alice.patch(f"/api/exports/{export['id']}", json={"hidden": True})
        project = self.alice.get(project_url).json()

        self.assertEqual(0, project["stats"]["exportCount"])
        self.assertIsNone(project["stats"]["latestExportAt"])

    def test_viewers_and_editors_without_the_lock_cannot_change_exports(self) -> None:
        export = self._new_export()
        url = f"/api/exports/{export['id']}"

        for client, status, code in ((self.vera, 403, "FORBIDDEN"), (self.bob, 409, "LOCKED")):
            for method, body in (("PATCH", {"hidden": True}), ("DELETE", None)):
                with self.subTest(code=code, method=method):
                    kwargs = {"json": body} if body is not None else {}
                    response = client.request(method, url, **kwargs)
                    self.assertEqual(status, response.status_code)
                    self.assertEqual(code, response.json()["error"]["code"])
        self.assertFalse(self.vera.get(url).json()["hidden"])
        self.assertEqual(200, self.bob.get(export["downloadUrl"]).status_code)

    def test_patch_takes_only_a_boolean_hidden(self) -> None:
        export = self._new_export()
        for body in ({}, {"hidden": "yes"}, {"hidden": 1}, {"hidden": True, "note": "x"}):
            with self.subTest(body=body):
                response = self.alice.patch(f"/api/exports/{export['id']}", json=body)
                self.assertEqual(422, response.status_code)

    def test_exports_survive_deleting_the_site_and_the_project(self) -> None:
        export = self._new_export()

        self.assertEqual(204, self.alice.delete(f"/api/sites/{self.site_id}").status_code)
        after_site = self.vera.get(f"/api/exports/{export['id']}")
        self.assertEqual(204, self.alice.delete(self.url).status_code)
        after_project = self.vera.get(f"/api/exports?projectId={self.project_id}").json()

        # Orphaned, and said so: first by its site, then by its project too.
        self.assertEqual({**export, "siteDeleted": True}, after_site.json())
        self.assertEqual([{**export, "siteDeleted": True, "projectDeleted": True}], after_project)
        self.assertEqual(200, self.vera.get(export["downloadUrl"]).status_code)
        self.assertEqual(404, self.vera.get(f"/api/pointcloud/{self.dataset_id}").status_code)
        # Without its project, any editor may delete it; viewers still may not.
        self.assertEqual(403, self.vera.delete(f"/api/exports/{export['id']}").status_code)
        self.assertEqual(204, self.bob.delete(f"/api/exports/{export['id']}").status_code)
        self.assertFalse(self._export_file(export).exists())

    def test_any_reader_prepares_a_read_only_3d_view_of_the_export_file(self) -> None:
        export = self._new_export()
        self.alice.delete(f"/api/sites/{self.site_id}")

        job = self.vera.post(f"/api/exports/{export['id']}/viewer")
        self.assertEqual(202, job.status_code, job.text)
        done = self.wait(job.json()["id"])
        self.assertEqual(("succeeded", export["id"]), (done["state"], done["resultId"]))
        # Converted from the export's own file, not the (deleted) site's dataset.
        self.assertEqual(self._export_file(export), self.convert.inputs[-1])
        shown = self.vera.get(f"/api/exports/{export['id']}").json()
        self.assertEqual(f"/api/exports/{export['id']}/viewer/metadata.json", shown["viewerUrl"])
        self.assertEqual(200, self.vera.get(shown["viewerUrl"]).status_code)
        self.assertEqual(
            b"octree", self.vera.get(f"/api/exports/{export['id']}/viewer/octree.bin").content
        )
        self.assertEqual(404, self.vera.get(f"/api/exports/{export['id']}/viewer/../x").status_code)

        again = self.vera.post(f"/api/exports/{export['id']}/viewer").json()
        self.assertEqual("succeeded", again["state"])
        self.assertEqual(1, self.convert.inputs.count(self._export_file(export)))

        self.assertEqual(204, self.alice.delete(f"/api/exports/{export['id']}").status_code)
        self.assertFalse(self.root.joinpath("converted", export["id"]).exists())

    def test_the_extent_is_the_site_polygon_at_export_time(self) -> None:
        before = self.site(self.site_id)
        export = self._new_export()
        # The list carries the extent too: the explore map reads every export at once.
        self.assertEqual([export], self.vera.get("/api/exports").json())
        moved = [[x + 10.0, y] for x, y in SITE]

        response = self.patch(self.site_id, polygon=to_wgs84(moved))
        self.assertEqual(200, response.status_code, response.text)
        after_move = self.vera.get(f"/api/exports/{export['id']}").json()
        self.alice.delete(f"/api/sites/{self.site_id}")
        self.alice.delete(self.url)
        after_project = self.vera.get(f"/api/exports/{export['id']}").json()

        self.assertNotEqual(before["polygon"], response.json()["polygon"])
        for record in (export, after_move, after_project):
            self.assertEqual(before["polygon"], record["polygon"])
            self.assertEqual(before["polygonCrs"], record["polygonCrs"])
            self.assertEqual(
                (before["layerId"], "Grid", "export"),
                (record["layerId"], record["layerLabel"], record["extentSource"]),
            )
        self.assertEqual(
            [[300_045.0, 6_160_005.0], [300_145.0, 6_160_035.0]],
            [
                [
                    round(min(p[0] for p in export["polygonCrs"]), 3),
                    round(min(p[1] for p in export["polygonCrs"]), 3),
                ],
                [
                    round(max(p[0] for p in export["polygonCrs"]), 3),
                    round(max(p[1] for p in export["polygonCrs"]), 3),
                ],
            ],
        )

    def test_the_layer_label_falls_back_to_the_tiles_the_site_was_built_from(self) -> None:
        connection = connect(self.root / "app.db")
        self.addCleanup(connection.close)
        tile_ids = self.site(self.site_id)["tileIds"]

        self.assertEqual(
            "Grid", layer_label(connection, self.project_id, self.tiles[0]["layerId"], [])
        )
        self.assertEqual("Grid", layer_label(connection, self.project_id, "layer_gone", tile_ids))
        self.assertIsNone(layer_label(connection, self.project_id, "layer_gone", []))

    def test_delete_removes_the_row_and_the_file(self) -> None:
        export = self._new_export()

        response = self.alice.delete(f"/api/exports/{export['id']}")

        self.assertEqual(204, response.status_code)
        self.assertFalse(self._export_file(export).exists())
        self.assertEqual(404, self.vera.get(f"/api/exports/{export['id']}").status_code)
        self.assertEqual(404, self.alice.delete(f"/api/exports/{export['id']}").status_code)
        self.assertEqual(self._dataset_file().stat().st_size > 0, True)


if __name__ == "__main__":
    unittest.main()
