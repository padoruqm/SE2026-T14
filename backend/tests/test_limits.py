from __future__ import annotations

import unittest

from auth_fixtures import secured_settings
from site_fixtures import FakeSiteProcessor, SiteApiCase

from app.main import create_app
from app.processing.errors import ProcessorTimeoutError


class SizeEstimateTest(SiteApiCase):
    def test_the_estimate_counts_the_covered_share_of_each_tile(self) -> None:
        site = self.new_site()
        estimate = self.vera.get(f"/api/sites/{site['id']}/estimate").json()
        # 30% of tile 0 and 30% of tile 1 (60 points each); the build keeps 30.
        self.assertEqual((36, 2, "ok"), (estimate["points"], estimate["tiles"], estimate["level"]))
        self.assertAlmostEqual(3000.0, estimate["areaM2"], delta=1)

    def test_the_limits_say_what_the_server_allows(self) -> None:
        limits = self.vera.get("/api/limits").json()
        self.assertEqual(50_000_000, limits["siteWarnPoints"])
        self.assertEqual(150_000_000, limits["siteMaxPoints"])
        self.assertEqual(1, limits["jobWorkers"])
        self.assertGreater(limits["diskFreeBytes"], 0)

    def test_uploads_and_builds_stop_when_the_disk_is_nearly_full(self) -> None:
        site = self.new_site()
        self.app.state.storage.min_free_bytes = 1 << 62
        response = self.alice.post(f"/api/sites/{site['id']}/build")
        self.assertEqual(409, response.status_code)
        self.assertIn("disk is nearly full", response.json()["error"]["message"])
        upload = self.alice.post(
            f"{self.url}/tiles", files={"file": ("x.las", b"LASF", "application/octet-stream")}
        )
        self.assertIn("disk is nearly full", upload.json()["error"]["message"])


class SmallLimitsTest(SiteApiCase):
    def make_app(self):  # type: ignore[no-untyped-def]
        settings = secured_settings(
            self.root, max_upload_bytes=4 * 1024 * 1024, site_warn_points=20, site_max_points=30
        )
        return create_app(settings, self.convert, clock=self.clock, site_processor=self.pdal)

    def test_a_site_over_the_limit_is_refused_with_its_size(self) -> None:
        site = self.new_site()
        self.assertEqual("over", self.vera.get(f"/api/sites/{site['id']}/estimate").json()["level"])
        response = self.alice.post(f"/api/sites/{site['id']}/build")
        self.assertEqual(409, response.status_code)
        self.assertIn(
            "too large: about 36 points, the limit is 30", response.json()["error"]["message"]
        )
        self.assertEqual("empty", self.site(site["id"])["status"])


class TimeoutTest(SiteApiCase):
    def make_site_processor(self):  # type: ignore[no-untyped-def]
        return FakeSiteProcessor(error=ProcessorTimeoutError("pdal"))

    def test_a_step_that_runs_too_long_says_so(self) -> None:
        job = self.build(self.new_site()["id"])
        self.assertEqual(("failed", "TIMEOUT"), (job["state"], job["error"]["code"]))
        self.assertIn("took too long", job["error"]["message"])


class LeftoversTest(unittest.TestCase):
    def test_work_left_by_a_stopped_server_is_removed_at_start(self) -> None:
        import tempfile
        from pathlib import Path

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / "converted" / ".pc_1-abc" / "viewer").mkdir(parents=True)
        (root / "converted" / "pc_2").mkdir()
        (root / "uploads").mkdir()
        (root / "uploads" / "pc_3.laz.part").write_bytes(b"half")
        (root / "uploads" / "pc_4.laz").write_bytes(b"whole")

        create_app(secured_settings(root))

        self.assertFalse((root / "converted" / ".pc_1-abc").exists())
        self.assertTrue((root / "converted" / "pc_2").exists())
        self.assertFalse((root / "uploads" / "pc_3.laz.part").exists())
        self.assertTrue((root / "uploads" / "pc_4.laz").exists())


if __name__ == "__main__":
    unittest.main()


class AssetsTest(SiteApiCase):
    def test_the_admin_sees_every_stored_asset_with_its_size(self) -> None:
        from auth_fixtures import anonymous

        site = self.new_site("Harbour")
        self.assertEqual("succeeded", self.build(site["id"])["state"])
        job = self.export(site["id"], "laz")
        self.alice.delete(f"/api/sites/{site['id']}")
        admin = anonymous(self, self.app)
        admin.post("/api/auth/login", json={"username": "admin", "password": "admin"})

        assets = admin.get("/api/admin/assets").json()
        by_kind: dict[str, list[dict]] = {}
        for asset in assets:
            by_kind.setdefault(asset["kind"], []).append(asset)
        self.assertEqual(4, len(by_kind["tile"]))
        self.assertTrue(all(tile["sizeBytes"] > 0 for tile in by_kind["tile"]))
        export = next(a for a in by_kind["export"] if a["id"] == job["resultId"])
        self.assertIn("orphan: site deleted", export["detail"])
        self.assertGreater(export["sizeBytes"], 0)
        self.assertEqual(f"/exports/{export['id']}", export["link"])
        self.assertIn("app.db", [a["id"] for a in by_kind["other"]])
        self.assertEqual(403, self.alice.get("/api/admin/assets").status_code)


class UnbuiltSiteLayerTest(SiteApiCase):
    def test_a_never_built_site_finds_its_survey_after_the_first_tile_goes(self) -> None:
        site = self.new_site()
        # The layer id comes from the first tile of the survey: deleting it renames the layer.
        self.assertEqual(
            204, self.alice.delete(f"{self.url}/tiles/{self.tiles[0]['id']}").status_code
        )
        estimate = self.vera.get(f"/api/sites/{site['id']}/estimate")
        self.assertEqual(200, estimate.status_code, estimate.text)
        self.assertEqual("succeeded", self.build(site["id"])["state"])
