from __future__ import annotations

import unittest

from site_fixtures import SiteApiCase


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


if __name__ == "__main__":
    unittest.main()
