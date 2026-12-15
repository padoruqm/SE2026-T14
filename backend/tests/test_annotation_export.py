from __future__ import annotations

import csv
import io
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from auth_fixtures import FakeClock, build_secured_app, signed_in
from test_tiles_api import files, las_bytes

from app.services.annotation_export import content_disposition

NS = {"k": "http://www.opengis.net/kml/2.2"}
BASE_COLUMNS = [
    "id",
    "title",
    "note",
    "lon",
    "lat",
    "x",
    "y",
    "z",
    "crs",
    "site_id",
    "created_by",
    "created_at",
    "kind",
    "unit",
    "length_2d",
    "length_3d",
    "height_diff",
    "area",
    "perimeter",
    "wkt",
]
TRICKY_TITLE = "Rock & \"pool\" <north> 'ledge' Đá Bãi Biển ✓"


class AnnotationExportTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.app = build_secured_app(Path(temporary_directory.name), FakeClock())
        self.alice = signed_in(self, self.app, "alice")
        self.viewer = signed_in(self, self.app, "vera")
        self.project_id = self.alice.post("/api/projects", json={"name": "Kiama 2011"}).json()["id"]
        self.url = f"/api/projects/{self.project_id}"
        self.alice.post(f"{self.url}/lock")
        self.alice.post(
            f"{self.url}/tiles", files=files("kiama.laz", las_bytes(east=302000, north=6160000))
        )

    def add(self, **body) -> dict:
        response = self.alice.post(f"{self.url}/annotations", json=body)
        self.assertEqual(201, response.status_code, response.text)
        return response.json()

    def export(self, export_format: str):
        response = self.viewer.get(
            f"{self.url}/annotations/export", params={"format": export_format}
        )
        self.assertEqual(200, response.status_code, response.text)
        return response

    def placemarks(self) -> tuple[ET.Element, list[ET.Element]]:
        root = ET.fromstring(self.export("kml").content)
        return root, root.findall("k:Document/k:Placemark", NS)

    def rows(self) -> tuple[list[str], list[dict[str, str]]]:
        text = self.export("csv").content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text, newline=""))
        return list(reader.fieldnames or []), list(reader)

    def test_an_empty_project_gives_a_valid_empty_kml_and_csv(self) -> None:
        kml = self.export("kml")
        root, placemarks = self.placemarks()

        self.assertEqual("application/vnd.google-earth.kml+xml", kml.headers["content-type"])
        self.assertEqual(
            'attachment; filename="pce_Kiama_2011_annotations.kml"',
            kml.headers["content-disposition"],
        )
        self.assertTrue(kml.content.startswith(b"<?xml version='1.0' encoding='UTF-8'?>"))
        self.assertEqual("{http://www.opengis.net/kml/2.2}kml", root.tag)
        self.assertEqual("Kiama 2011", root.findtext("k:Document/k:name", namespaces=NS))
        self.assertEqual([], placemarks)
        csv_response = self.export("csv")
        self.assertEqual("text/csv; charset=utf-8", csv_response.headers["content-type"])
        self.assertEqual(
            'attachment; filename="pce_Kiama_2011_annotations.csv"',
            csv_response.headers["content-disposition"],
        )
        self.assertEqual((BASE_COLUMNS, []), self.rows())

    def test_kml_points_stand_at_their_height_or_on_the_ground_without_one(self) -> None:
        by_map = self.add(title="Blowhole", lon=150.8641, lat=-34.6716)
        by_pick = self.add(title="Platform", x=303000.0, y=6161000.0, z=4.25)

        _, placemarks = self.placemarks()

        self.assertEqual(
            ["Blowhole", "Platform"], [p.findtext("k:name", namespaces=NS) for p in placemarks]
        )
        self.assertEqual([by_map["id"], by_pick["id"]], [p.get("id") for p in placemarks])
        expected = (("clampToGround", "0", None), ("absolute", "4.25", "1"))
        for placemark, annotation, (mode, z, extrude) in zip(
            placemarks, (by_map, by_pick), expected, strict=True
        ):
            point = placemark.find("k:Point", NS)
            self.assertEqual(mode, point.findtext("k:altitudeMode", namespaces=NS))
            self.assertEqual(extrude, point.findtext("k:extrude", namespaces=NS))
            lon, lat, height = point.findtext("k:coordinates", namespaces=NS).split(",")
            self.assertAlmostEqual(annotation["lon"], float(lon), delta=1e-8)
            self.assertAlmostEqual(annotation["lat"], float(lat), delta=1e-8)
            self.assertEqual(z, height)
        self.assertGreater(
            float(placemarks[0].findtext("k:Point/k:coordinates", namespaces=NS).split(",")[0]), 150
        )

    def test_kml_description_has_the_note_position_height_and_attributes(self) -> None:
        self.add(
            title="Platform",
            note="Wave-cut <b>platform</b>\nsecond line",
            x=303000.0,
            y=6161000.0,
            z=4.25,
            attributes={"rock": "latite", "safe": False, "count": 3},
        )
        self.add(title="No height", lon=150.8641, lat=-34.6716)

        _, placemarks = self.placemarks()
        description = placemarks[0].findtext("k:description", namespaces=NS)

        self.assertIn("<p>Wave-cut &lt;b&gt;platform&lt;/b&gt;<br>second line</p>", description)
        self.assertIn("x, y (in EPSG:28356)</th><td>303000.000, 6161000.000", description)
        self.assertIn("z (in EPSG:28356)</th><td>4.250", description)
        self.assertNotIn("AHD", description)
        self.assertIn('<th align="left">rock</th><td>latite</td>', description)
        self.assertIn('<th align="left">safe</th><td>false</td>', description)
        self.assertIn("by alice at 2026-12-02T10:00:00.000Z", description)
        self.assertIn(
            "z (in EPSG:28356)</th><td>not set",
            placemarks[1].findtext("k:description", namespaces=NS),
        )
        data = {
            d.get("name"): d.findtext("k:value", namespaces=NS)
            for d in placemarks[0].findall("k:ExtendedData/k:Data", NS)
        }
        self.assertEqual("4.25", data["z"])
        self.assertEqual("EPSG:28356", data["crs"])
        self.assertEqual("latite", data["rock"])

    def test_kml_escapes_special_characters(self) -> None:
        self.add(
            title=TRICKY_TITLE,
            note="a & b < c",
            lon=150.8641,
            lat=-34.6716,
            attributes={"k&<": "v\"'>"},
        )
        hostile = self.alice.post("/api/projects", json={"name": "A & <B>"}).json()

        root, placemarks = self.placemarks()
        raw = self.export("kml").content

        self.assertEqual(TRICKY_TITLE, placemarks[0].findtext("k:name", namespaces=NS))
        self.assertIn(b'Rock &amp; "pool" &lt;north&gt;', raw)
        self.assertIn("Đá Bãi Biển ✓".encode(), raw)
        self.assertNotIn(b"<north>", raw)
        description = placemarks[0].findtext("k:description", namespaces=NS)
        self.assertIn("a &amp; b &lt; c", description)
        self.assertIn("k&amp;&lt;", description)
        self.alice.post(f"/api/projects/{hostile['id']}/lock")
        other = self.viewer.get(f"/api/projects/{hostile['id']}/annotations/export?format=kml")
        self.assertEqual(
            "A & <B>", ET.fromstring(other.content).findtext("k:Document/k:name", namespaces=NS)
        )
        self.assertEqual(
            'attachment; filename="pce_A_&_B_annotations.kml"',
            other.headers["content-disposition"],
        )

    def test_csv_has_one_row_per_annotation_and_the_union_of_attribute_keys(self) -> None:
        first = self.add(
            title=TRICKY_TITLE,
            note="two\nlines, with comma",
            x=303000.0,
            y=6161000.0,
            z=4.25,
            attributes={"rock": "latite", "safe": True, "title": "clash"},
        )
        second = self.add(
            title="Blowhole", lon=150.8641, lat=-34.6716, attributes={"depth": 1.5, "zone": None}
        )

        columns, rows = self.rows()

        # Sorted by key; a key that clashes with a fixed column gets a prefix.
        self.assertEqual(BASE_COLUMNS + ["depth", "rock", "safe", "attr_title", "zone"], columns)
        self.assertEqual(2, len(rows))
        self.assertEqual(
            {
                "id": first["id"],
                "title": TRICKY_TITLE,
                "note": "two\nlines, with comma",
                "x": "303000.0",
                "y": "6161000.0",
                "z": "4.25",
                "crs": "EPSG:28356",
                "site_id": "",
                "created_by": "alice",
                "created_at": "2026-12-02T10:00:00.000Z",
                "attr_title": "clash",
                "depth": "",
                "rock": "latite",
                "safe": "true",
                "zone": "",
                "kind": "point",
                "unit": "",
                "length_2d": "",
                "length_3d": "",
                "height_diff": "",
                "area": "",
                "perimeter": "",
                "wkt": "POINT Z (303000.0 6161000.0 4.25)",
            },
            {k: v for k, v in rows[0].items() if k not in ("lon", "lat")},
        )
        self.assertEqual(first["lon"], float(rows[0]["lon"]))
        self.assertEqual(first["lat"], float(rows[0]["lat"]))
        self.assertEqual(
            ("", "", "1.5", ""),
            (rows[1]["z"], rows[1]["site_id"], rows[1]["depth"], rows[1]["rock"]),
        )
        self.assertEqual(second["x"], float(rows[1]["x"]))
        self.assertTrue(self.export("csv").content.startswith(b"\xef\xbb\xbfid,title,"))

    def test_an_unknown_or_missing_format_is_refused(self) -> None:
        for query in ("?format=shp", ""):
            with self.subTest(query=query):
                response = self.viewer.get(f"{self.url}/annotations/export{query}")
                self.assertEqual(422, response.status_code)
                self.assertEqual("VALIDATION_ERROR", response.json()["error"]["code"])
        self.assertEqual(
            404, self.viewer.get("/api/projects/prj_x/annotations/export?format=kml").status_code
        )


class ContentDispositionTest(unittest.TestCase):
    def test_names_are_sanitized(self) -> None:
        cases = {
            "Kiama": 'attachment; filename="pce_Kiama_annotations.csv"',
            'a/b\\c:d*e?f"g<h>i|j;k': 'attachment; filename="pce_a_b_c_d_e_f_g_h_i_j_k_annotations.csv"',
            "  ..  ": 'attachment; filename="pce_project_annotations.csv"',
            "Bãi biển": (
                'attachment; filename="pce_B_i_bi_n_annotations.csv"; '
                "filename*=UTF-8''pce_B%C3%A3i_bi%E1%BB%83n_annotations.csv"
            ),
        }
        for name, header in cases.items():
            with self.subTest(name=name):
                self.assertEqual(header, content_disposition(name, "csv"))


if __name__ == "__main__":
    unittest.main()
