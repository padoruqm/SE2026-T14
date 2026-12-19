from __future__ import annotations

import unittest

from auth_fixtures import anonymous
from site_fixtures import SiteApiCase


class NotesAndAppearanceTest(SiteApiCase):
    def test_editors_with_the_lock_write_notes_on_projects_and_sites(self) -> None:
        site = self.new_site("Harbour")
        project = self.alice.patch(self.url, json={"note": "  Survey of 2011  "}).json()
        self.assertEqual("Survey of 2011", project["note"])
        noted = self.patch(site["id"], note="Check the breakwater").json()
        self.assertEqual("Check the breakwater", noted["note"])
        # A note is not a change of the data: the site stays as built (or not).
        self.assertEqual(site["status"], noted["status"])

        self.assertEqual(409, self.patch(site["id"], client=self.bob, note="mine").status_code)
        self.assertEqual(403, self.patch(site["id"], client=self.vera, note="mine").status_code)

        cleared = self.patch(site["id"], note="").json()
        self.assertIsNone(cleared["note"])

    def test_editors_recolour_and_reorder_projects_without_the_lock(self) -> None:
        second = self.bob.post("/api/projects", json={"name": "Second"}).json()

        coloured = self.bob.put(f"{self.url}/appearance", json={"color": "#ff8800"})
        self.assertEqual(200, coloured.status_code, coloured.text)
        self.assertEqual("#ff8800", coloured.json()["color"])
        self.assertEqual(
            422, self.bob.put(f"{self.url}/appearance", json={"color": "red"}).status_code
        )
        self.assertEqual(
            403, self.vera.put(f"{self.url}/appearance", json={"color": None}).status_code
        )

        self.assertEqual(
            204, self.bob.put("/api/projects/order", json={"ids": [second["id"]]}).status_code
        )
        listed = [p["id"] for p in self.vera.get("/api/projects").json()]
        self.assertEqual([second["id"], self.project_id], listed)


if __name__ == "__main__":
    unittest.main()


class AuditNamesTest(SiteApiCase):
    def test_the_log_names_what_was_done_to_what_and_where(self) -> None:
        site = self.new_site("Harbour")
        self.assertEqual("succeeded", self.build(site["id"])["state"])
        job = self.export(site["id"], "laz")
        export = self.vera.get(f"/api/exports/{job['resultId']}").json()
        self.alice.patch(f"/api/exports/{export['id']}", json={"hidden": True})

        admin = anonymous(self, self.app)
        admin.post("/api/auth/login", json={"username": "admin", "password": "admin"})
        log = {
            (e["action"], e["targetName"], e["projectName"])
            for e in admin.get("/api/admin/audit").json()
        }
        project = self.project_name
        self.assertIn(("upload tile", "Grid_0001.las", project), log)
        self.assertIn(("create site", "Harbour", project), log)
        self.assertIn(("build site", "Harbour", project), log)
        self.assertIn(("export site", "Harbour", project), log)
        self.assertIn(("hide export", export["filename"], project), log)
        self.assertIn(("take the lock of project", project, project), log)
