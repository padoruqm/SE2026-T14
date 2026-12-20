from __future__ import annotations

import unittest

from pyproj import Geod
from site_fixtures import SITE, SiteApiCase, to_wgs84

from app.db import connect
from app.services import projects as projects_service

GEOD = Geod(ellps="WGS84")
CLASS_FILTER = {"type": "classFilter", "keep": [2, 9], "excludeOverlap": True}


def tile_area_km2(index: int) -> float:
    """Geodesic area of grid tile `index` (X 300000 + 100 N .. + 90, Y 6160000 .. 6160050)."""
    x0 = 300_000.0 + 100.0 * index
    ring = to_wgs84(
        [
            [x0, 6_160_000.0],
            [x0 + 90, 6_160_000.0],
            [x0 + 90, 6_160_050.0],
            [x0, 6_160_050.0],
            [x0, 6_160_000.0],
        ]
    )
    area, _ = GEOD.polygon_area_perimeter([p[0] for p in ring], [p[1] for p in ring])
    return abs(area) / 1e6


class ProjectStatsTest(SiteApiCase):
    """Three grid tiles (default layer) plus one tile of another survey over tile 0."""

    def _project(self, client=None) -> dict:  # type: ignore[no-untyped-def]
        projects = (client or self.vera).get("/api/projects").json()
        return next(p for p in projects if p["id"] == self.project_id)

    def test_stats_count_points_area_sites_exports_and_annotations(self) -> None:
        ready = self.new_site("Ready")["id"]
        self.assertEqual("succeeded", self.build(ready)["state"])
        stale = self.new_site("Stale", [[x, y + 1] for x, y in SITE])["id"]
        self.assertEqual("succeeded", self.build(stale)["state"])
        self.patch(stale, recipe={"version": 1, "ops": [CLASS_FILTER]})
        self.new_site("Empty", [[x, y + 2] for x, y in SITE])
        self.clock.advance(60)
        first = self.export(ready)["resultId"]
        self.clock.advance(60)
        hidden = self.export(ready)["resultId"]
        self.alice.patch(f"/api/exports/{hidden}", json={"hidden": True})
        for title in ("Outfall", "Rock shelf"):
            self.clock.advance(60)
            response = self.alice.post(
                f"{self.url}/annotations", json={"title": title, "x": 300_050.0, "y": 6_160_010.0}
            )
            self.assertEqual(201, response.status_code, response.text)

        for client in (self.vera, self.alice):
            stats = self._project(client)["stats"]
            with self.subTest(user=client):
                self.assertEqual(4 * 60, stats["pointCount"])
                self.assertAlmostEqual(
                    sum(tile_area_km2(i) for i in range(3)), stats["areaKm2"], places=12
                )
                self.assertEqual(
                    {"empty": 1, "building": 0, "ready": 1, "stale": 1, "failed": 0},
                    stats["siteStatusCounts"],
                )
                self.assertEqual(1, stats["exportCount"])
                self.assertEqual(
                    self.vera.get(f"/api/exports/{first}").json()["createdAt"],
                    stats["latestExportAt"],
                )
                self.assertEqual("2026-12-02T10:01:00.000Z", stats["latestExportAt"])
                self.assertEqual(2, stats["annotationCount"])
                self.assertEqual("2026-12-02T10:04:00.000Z", stats["lastActivityAt"])

    def test_last_activity_follows_tiles_sites_exports_and_annotations(self) -> None:
        start = self._project()["stats"]["lastActivityAt"]
        self.assertEqual("2026-12-02T10:00:00.000Z", start)

        self.clock.advance(10)
        site = self.new_site("Later")["id"]
        self.assertEqual("2026-12-02T10:00:10.000Z", self._project()["stats"]["lastActivityAt"])
        self.clock.advance(10)
        self.assertEqual("succeeded", self.build(site)["state"])
        self.assertEqual("2026-12-02T10:00:20.000Z", self._project()["stats"]["lastActivityAt"])
        self.clock.advance(10)
        annotation = self.alice.post(
            f"{self.url}/annotations", json={"title": "Pin", "x": 300_050.0, "y": 6_160_010.0}
        ).json()
        self.clock.advance(10)
        self.alice.patch(f"/api/annotations/{annotation['id']}", json={"title": "Pin 2"})
        self.assertEqual("2026-12-02T10:00:40.000Z", self._project()["stats"]["lastActivityAt"])

    def test_the_thumbnail_has_every_tile_and_site_outline(self) -> None:
        site = self.new_site("Beach")
        thumbnail = self._project()["thumbnail"]

        self.assertEqual(4, len(thumbnail["tiles"]))
        self.assertEqual(
            [True, True, True, False], [tile["inDefaultLayer"] for tile in thumbnail["tiles"]]
        )
        for tile, uploaded in zip(thumbnail["tiles"], [*self.tiles, self.other]):
            footprint = self.vera.get(f"{self.url}/footprints").json()["features"]
            expected = next(f for f in footprint if f["properties"]["id"] == uploaded["id"])
            ring = expected["geometry"]["coordinates"][0]
            self.assertEqual([[round(x, 6), round(y, 6)] for x, y in ring], tile["ring"])
        self.assertEqual(
            [{"ring": [[round(x, 6), round(y, 6)] for x, y in site["polygon"]], "status": "empty"}],
            thumbnail["sites"],
        )
        lons = [p[0] for t in thumbnail["tiles"] for p in t["ring"]]
        lats = [p[1] for t in thumbnail["tiles"] for p in t["ring"]]
        self.assertEqual([min(lons), min(lats), max(lons), max(lats)], thumbnail["bounds"])

    def test_the_single_project_answer_has_the_same_stats(self) -> None:
        self.new_site("Beach")
        listed = self._project()
        single = self.vera.get(self.url).json()

        self.assertEqual(listed["stats"], single["stats"])
        self.assertEqual(listed["thumbnail"], single["thumbnail"])

    def test_listing_reads_a_fixed_number_of_queries_whatever_the_project_count(self) -> None:
        connection = connect(self.root / "app.db")
        self.addCleanup(connection.close)
        statements: list[str] = []
        connection.set_trace_callback(statements.append)

        projects_service.list_projects(connection, self.clock())
        one_project = len(statements)
        for index in range(4):
            self.alice.post("/api/projects", json={"name": f"Extra {index}"})
        statements.clear()
        listed = projects_service.list_projects(connection, self.clock())

        self.assertEqual(5, len(listed))
        self.assertEqual(one_project, len(statements))


if __name__ == "__main__":
    unittest.main()
