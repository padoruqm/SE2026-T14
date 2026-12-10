from __future__ import annotations

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from auth_fixtures import FakeClock, build_secured_app, signed_in
from las_fixtures import Vlr, build_las, geotiff_key_directory
from pyproj import Transformer

PROJECTED_CS_TYPE_KEY = 3072


def las_bytes(
    epsg: int | None = 28356,
    east: float = 330000,
    north: float = 6236000,
    size: float = 2000,
    payload: bytes = b"",
    point_count: int = 1000,
    creation_year: int = 0,
) -> bytes:
    vlrs = ()
    if epsg is not None:
        data = geotiff_key_directory((PROJECTED_CS_TYPE_KEY, epsg))
        vlrs = (Vlr("LASF_Projection", 34735, data),)
    return build_las(
        minor_version=4,
        point_count=point_count,
        min_xyz=(east, north, 10.0),
        max_xyz=(east + size, north + size, 60.0),
        vlrs=vlrs,
        payload=payload,
        creation_year=creation_year,
    )


def files(name: str, content: bytes) -> dict:
    return {"file": (name, content, "application/octet-stream")}


class TilesApiTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.root = Path(temporary_directory.name)
        self.app = build_secured_app(self.root, FakeClock())
        self.alice = signed_in(self, self.app, "alice")
        self.bob = signed_in(self, self.app, "bob")
        self.viewer = signed_in(self, self.app, "vera")
        self.project_id = self.alice.post("/api/projects", json={"name": "P"}).json()["id"]
        self.url = f"/api/projects/{self.project_id}"
        self.alice.post(f"{self.url}/lock")

    def upload(self, name: str, content: bytes, client=None):
        return (client or self.alice).post(f"{self.url}/tiles", files=files(name, content))

    def stored_files(self) -> list[Path]:
        directory = self.root / "projects" / self.project_id / "tiles"
        return sorted(directory.glob("*")) if directory.is_dir() else []

    def project(self) -> dict:
        return self.viewer.get(self.url).json()

    def test_upload_returns_the_tile_and_stores_the_file(self) -> None:
        response = self.upload("a.laz", las_bytes())

        self.assertEqual(201, response.status_code, response.text)
        tile = response.json()
        self.assertEqual(
            {
                "id",
                "filename",
                "sizeBytes",
                "pointCount",
                "crs",
                "bounds",
                "crsMatchesProject",
                "overlaps",
                "layerId",
                "layerLabel",
                "createdAt",
            },
            set(tile),
        )
        self.assertTrue(tile["id"].startswith("tile_"))
        self.assertEqual("a.laz", tile["filename"])
        self.assertEqual(len(las_bytes()), tile["sizeBytes"])
        self.assertEqual(1000, tile["pointCount"])
        self.assertEqual("EPSG:28356", tile["crs"])
        self.assertEqual(
            {
                "minX": 330000,
                "minY": 6236000,
                "minZ": 10,
                "maxX": 332000,
                "maxY": 6238000,
                "maxZ": 60,
            },
            tile["bounds"],
        )
        self.assertTrue(tile["crsMatchesProject"])
        self.assertEqual([], tile["overlaps"])
        self.assertEqual("a", tile["layerLabel"])
        self.assertTrue(tile["layerId"].startswith("layer_"))
        stored = self.stored_files()
        self.assertEqual([f"{tile['id']}.laz"], [path.name for path in stored])
        self.assertEqual(las_bytes(), stored[0].read_bytes())

    def test_a_las_and_a_copc_laz_name_are_accepted(self) -> None:
        self.assertEqual(201, self.upload("a.las", las_bytes()).status_code)
        self.assertEqual(201, self.upload("b.copc.laz", las_bytes(east=340000)).status_code)
        self.assertEqual(["a.las", "b.copc.laz"], [t["filename"] for t in self.list()])

    def list(self) -> list[dict]:
        return self.viewer.get(f"{self.url}/tiles").json()

    def test_footprint_is_the_reprojected_bounds_in_lon_lat(self) -> None:
        self.upload("a.laz", las_bytes())

        collection = self.viewer.get(f"{self.url}/footprints").json()

        ring = collection["features"][0]["geometry"]["coordinates"][0]
        to_wgs84 = Transformer.from_crs("EPSG:28356", "EPSG:4326", always_xy=True)
        corners = [(330000, 6236000), (332000, 6236000), (332000, 6238000), (330000, 6238000)]
        self.assertEqual(5, len(ring))
        self.assertEqual(ring[0], ring[-1])
        for point, corner in zip(ring, corners):
            lon, lat = to_wgs84.transform(*corner)
            self.assertAlmostEqual(lon, point[0], delta=1e-6)
            self.assertAlmostEqual(lat, point[1], delta=1e-6)
        self.assertAlmostEqual(151.1, ring[0][0], delta=0.1)
        self.assertAlmostEqual(-33.97, ring[0][1], delta=0.1)

    def test_footprints_is_a_geojson_collection_with_tile_properties(self) -> None:
        tile = self.upload("a.laz", las_bytes()).json()

        collection = self.viewer.get(f"{self.url}/footprints").json()

        self.assertEqual("FeatureCollection", collection["type"])
        self.assertEqual(
            ["tile", "layer"], [f["properties"]["kind"] for f in collection["features"]]
        )
        feature = collection["features"][0]
        self.assertEqual("Feature", feature["type"])
        self.assertEqual("Polygon", feature["geometry"]["type"])
        self.assertEqual(
            {
                "kind": "tile",
                "id": tile["id"],
                "name": "a.laz",
                "pointCount": 1000,
                "sizeBytes": tile["sizeBytes"],
                "crs": "EPSG:28356",
                "crsMatchesProject": True,
                "layerId": tile["layerId"],
                "layerLabel": "a",
                "inDefaultLayer": True,
                "overlaps": [],
            },
            feature["properties"],
        )

    def test_footprints_of_an_empty_project_has_no_features(self) -> None:
        self.assertEqual(
            {"type": "FeatureCollection", "features": []},
            self.viewer.get(f"{self.url}/footprints").json(),
        )

    def test_the_first_tile_sets_the_project_crs_and_counts_tiles(self) -> None:
        self.assertIsNone(self.project()["crs"])
        self.assertEqual(0, self.project()["tileCount"])

        self.upload("a.laz", las_bytes())
        self.upload("b.laz", las_bytes(east=340000))

        project = self.project()
        self.assertEqual("EPSG:28356", project["crs"])
        self.assertEqual(2, project["tileCount"])
        self.assertEqual(2, next(p for p in self.viewer.get("/api/projects").json())["tileCount"])

    def test_a_file_without_a_crs_is_refused_and_not_kept(self) -> None:
        response = self.upload("a.laz", las_bytes(epsg=None))

        self.assertEqual(422, response.status_code)
        error = response.json()["error"]
        self.assertEqual("CRS_REQUIRED", error["code"])
        self.assertIn("coordinate system", error["message"])
        self.assertEqual([], self.stored_files())
        self.assertEqual([], self.list())
        self.assertIsNone(self.project()["crs"])

    def test_a_corrupt_header_is_an_invalid_point_cloud(self) -> None:
        for content in (b"not a las file" * 20, b"LASF" + b"\0" * 20):
            with self.subTest(size=len(content)):
                response = self.upload("a.laz", content)

                self.assertEqual(422, response.status_code)
                self.assertEqual("INVALID_POINT_CLOUD", response.json()["error"]["code"])
        self.assertEqual([], self.stored_files())

    def test_an_unsupported_extension_is_refused(self) -> None:
        response = self.upload("a.txt", las_bytes())

        self.assertEqual(415, response.status_code)
        self.assertEqual("UNSUPPORTED_FILE_TYPE", response.json()["error"]["code"])

    def test_a_file_over_the_size_limit_is_refused_and_not_kept(self) -> None:
        app = build_secured_app(self.root / "small", FakeClock(), max_upload_bytes=600)
        alice = signed_in(self, app, "alice")
        project_id = alice.post("/api/projects", json={"name": "P"}).json()["id"]
        alice.post(f"/api/projects/{project_id}/lock")
        path = f"/api/projects/{project_id}/tiles"

        too_big = alice.post(path, files=files("a.laz", las_bytes(payload=b"x" * 500)))
        fits = alice.post(path, files=files("b.laz", las_bytes()))

        self.assertEqual(413, too_big.status_code)
        self.assertEqual("FILE_TOO_LARGE", too_big.json()["error"]["code"])
        self.assertEqual(201, fits.status_code, fits.text)
        stored = list((self.root / "small" / "projects" / project_id / "tiles").glob("*"))
        self.assertEqual(1, len(stored))

    def test_the_same_name_and_size_is_a_conflict_without_a_second_copy(self) -> None:
        self.assertEqual(201, self.upload("a.laz", las_bytes()).status_code)

        response = self.upload("a.laz", las_bytes())

        self.assertEqual(409, response.status_code)
        self.assertEqual("CONFLICT", response.json()["error"]["code"])
        self.assertEqual(1, len(self.stored_files()))
        self.assertEqual(1, len(self.list()))

    def test_the_same_name_with_another_size_is_another_tile(self) -> None:
        self.assertEqual(201, self.upload("a.laz", las_bytes()).status_code)

        response = self.upload("a.laz", las_bytes(payload=b"x"))

        self.assertEqual(201, response.status_code)
        self.assertEqual(2, len(self.stored_files()))

    def test_a_tile_in_another_crs_is_accepted_and_flagged(self) -> None:
        first = self.upload("gda94.laz", las_bytes(epsg=28356)).json()
        second = self.upload("gda2020.laz", las_bytes(epsg=7856)).json()

        self.assertEqual("EPSG:7856", second["crs"])
        self.assertTrue(first["crsMatchesProject"])
        self.assertFalse(second["crsMatchesProject"])
        self.assertEqual("EPSG:28356", self.project()["crs"])
        features = [
            f
            for f in self.viewer.get(f"{self.url}/footprints").json()["features"]
            if f["properties"]["kind"] == "tile"
        ]
        flags = {f["properties"]["name"]: f["properties"]["crsMatchesProject"] for f in features}
        self.assertEqual({"gda94.laz": True, "gda2020.laz": False}, flags)
        # Each footprint uses the tile's own CRS.
        to_wgs84 = Transformer.from_crs("EPSG:7856", "EPSG:4326", always_xy=True)
        ring = next(f for f in features if f["properties"]["name"] == "gda2020.laz")["geometry"][
            "coordinates"
        ][0]
        lon, lat = to_wgs84.transform(330000, 6236000)
        self.assertAlmostEqual(lon, ring[0][0], delta=1e-6)
        self.assertAlmostEqual(lat, ring[0][1], delta=1e-6)

    def test_overlapping_tiles_list_each_other_and_adjacent_ones_do_not(self) -> None:
        a = self.upload("a.laz", las_bytes()).json()
        b = self.upload("b.laz", las_bytes(east=331000)).json()  # half over a
        c = self.upload("c.laz", las_bytes(north=6238000)).json()  # north of a, touching

        tiles = {t["filename"]: t for t in self.list()}

        self.assertEqual([b["id"]], [o["id"] for o in tiles["a.laz"]["overlaps"]])
        self.assertEqual([a["id"]], [o["id"] for o in tiles["b.laz"]["overlaps"]])
        self.assertEqual([], tiles["c.laz"]["overlaps"])
        self.assertAlmostEqual(0.5, tiles["a.laz"]["overlaps"][0]["fraction"], delta=0.002)
        self.assertEqual(
            tiles["a.laz"]["overlaps"][0]["fraction"], tiles["b.laz"]["overlaps"][0]["fraction"]
        )
        feature_overlaps = {
            f["properties"]["name"]: len(f["properties"]["overlaps"])
            for f in self.viewer.get(f"{self.url}/footprints").json()["features"]
            if f["properties"]["kind"] == "tile"
        }
        self.assertEqual({"a.laz": 1, "b.laz": 1, "c.laz": 0}, feature_overlaps)
        self.assertEqual([], c["overlaps"])

    def test_the_fraction_is_taken_from_the_smaller_tile(self) -> None:
        big = self.upload("big.laz", las_bytes()).json()
        small = self.upload("small.laz", las_bytes(east=330500, north=6236500, size=1000)).json()

        tiles = {t["id"]: t for t in self.list()}

        self.assertAlmostEqual(1.0, tiles[small["id"]]["overlaps"][0]["fraction"], places=6)
        self.assertAlmostEqual(1.0, tiles[big["id"]]["overlaps"][0]["fraction"], places=6)

    def test_an_overlap_under_one_percent_is_not_reported(self) -> None:
        self.upload("a.laz", las_bytes())
        self.upload("b.laz", las_bytes(east=331990))  # 0.5% of a tile

        self.assertEqual([[], []], [t["overlaps"] for t in self.list()])

    def test_tiles_of_two_datums_over_the_same_ground_overlap_fully(self) -> None:
        a = self.upload("gda94.laz", las_bytes(epsg=28356)).json()
        b = self.upload("gda2020.laz", las_bytes(epsg=7856)).json()

        tiles = {t["id"]: t for t in self.list()}

        self.assertEqual([b["id"]], [o["id"] for o in tiles[a["id"]]["overlaps"]])
        self.assertAlmostEqual(1.0, tiles[a["id"]]["overlaps"][0]["fraction"], places=3)
        self.assertEqual([a["id"]], [o["id"] for o in tiles[b["id"]]["overlaps"]])

    def test_adjacent_tiles_of_a_survey_form_one_layer_with_the_union_bounds(self) -> None:
        self.upload("Surv_1_1.laz", las_bytes(east=330000))
        self.upload("Surv_1_2.laz", las_bytes(east=332000))

        project = self.project()
        tiles = self.list()

        self.assertEqual(1, len(project["layers"]))
        layer = project["layers"][0]
        self.assertEqual("Surv", layer["label"])
        self.assertEqual(2, layer["tileCount"])
        self.assertEqual(2000, layer["pointCount"])
        self.assertEqual("EPSG:28356", layer["crs"])
        self.assertEqual(layer["id"], project["defaultLayerId"])
        self.assertEqual({layer["id"]}, {t["layerId"] for t in tiles})
        to_wgs84 = Transformer.from_crs("EPSG:28356", "EPSG:4326", always_xy=True)
        corners = [to_wgs84.transform(x, y) for x in (330000, 334000) for y in (6236000, 6238000)]
        expected = [
            min(c[0] for c in corners),
            min(c[1] for c in corners),
            max(c[0] for c in corners),
            max(c[1] for c in corners),
        ]
        for actual, wanted in zip(layer["bounds_wgs84"], expected):
            self.assertAlmostEqual(wanted, actual, delta=1e-6)
        self.assertAlmostEqual(8.0, layer["areaKm2"], delta=0.05)

    def test_the_layer_feature_covers_exactly_the_bounds_of_its_tiles(self) -> None:
        self.upload("Surv_1_1.laz", las_bytes(east=330000))
        self.upload("Surv_1_2.laz", las_bytes(east=332000))

        features = self.viewer.get(f"{self.url}/footprints").json()["features"]

        layers = [f for f in features if f["properties"]["kind"] == "layer"]
        self.assertEqual(1, len(layers))
        properties = layers[0]["properties"]
        self.assertEqual(
            {"kind", "id", "name", "tileCount", "pointCount", "crs", "areaKm2", "isDefault"},
            set(properties),
        )
        self.assertEqual("Surv", properties["name"])
        self.assertTrue(properties["isDefault"])
        ring = layers[0]["geometry"]["coordinates"][0]
        to_wgs84 = Transformer.from_crs("EPSG:28356", "EPSG:4326", always_xy=True)
        corners = [(330000, 6236000), (334000, 6236000), (334000, 6238000), (330000, 6238000)]
        self.assertEqual(5, len(ring))
        for point, corner in zip(ring, corners):
            lon, lat = to_wgs84.transform(*corner)
            self.assertAlmostEqual(lon, point[0], delta=1e-6)
            self.assertAlmostEqual(lat, point[1], delta=1e-6)
        tile_features = [f for f in features if f["properties"]["kind"] == "tile"]
        self.assertTrue(all(f["properties"]["inDefaultLayer"] for f in tile_features))
        self.assertEqual({properties["id"]}, {f["properties"]["layerId"] for f in tile_features})

    def test_partially_overlapping_surveys_are_separate_layers(self) -> None:
        self.upload("Old2011_1_1.laz", las_bytes(east=330000, north=6236000))
        self.upload("Old2011_1_2.laz", las_bytes(east=332000, north=6236000))
        self.upload(
            "New2018_1_1.laz", las_bytes(east=330200, north=6236000)
        )  # 90% over Old2011_1_1

        project = self.project()
        tiles = {t["filename"]: t for t in self.list()}

        self.assertEqual(["Old2011", "New2018"], [layer["label"] for layer in project["layers"]])
        self.assertEqual([2, 1], [layer["tileCount"] for layer in project["layers"]])
        self.assertEqual(project["layers"][0]["id"], project["defaultLayerId"])
        self.assertEqual("New2018", tiles["New2018_1_1.laz"]["layerLabel"])
        fractions = {o["id"]: o["fraction"] for o in tiles["New2018_1_1.laz"]["overlaps"]}
        self.assertEqual(
            {tiles["Old2011_1_1.laz"]["id"], tiles["Old2011_1_2.laz"]["id"]}, set(fractions)
        )
        self.assertAlmostEqual(0.9, fractions[tiles["Old2011_1_1.laz"]["id"]], delta=0.002)
        self.assertAlmostEqual(0.1, fractions[tiles["Old2011_1_2.laz"]["id"]], delta=0.002)

    def test_the_same_survey_delivered_twice_overlapping_gets_a_second_layer(self) -> None:
        self.upload("Surv_1_1.laz", las_bytes())
        self.upload("Surv_1_2.laz", las_bytes(east=330200))

        labels = [layer["label"] for layer in self.project()["layers"]]

        self.assertEqual(["Surv", "Surv #2"], labels)

    def test_the_default_layer_sets_the_project_crs_and_flags_the_others(self) -> None:
        small = self.upload("Small_1_1.laz", las_bytes(epsg=7856, size=1000)).json()
        self.assertEqual("EPSG:7856", self.project()["crs"])
        self.assertTrue(small["crsMatchesProject"])

        self.upload("Big_1_1.laz", las_bytes(epsg=28356, east=340000))
        self.upload("Big_1_2.laz", las_bytes(epsg=28356, east=342000))

        project = self.project()
        tiles = {t["filename"]: t for t in self.list()}
        self.assertEqual("EPSG:28356", project["crs"])
        self.assertEqual(
            "Big",
            next(layer for layer in project["layers"] if layer["id"] == project["defaultLayerId"])[
                "label"
            ],
        )
        self.assertFalse(tiles["Small_1_1.laz"]["crsMatchesProject"])
        self.assertTrue(tiles["Big_1_1.laz"]["crsMatchesProject"])
        flags = {
            f["properties"]["name"]: f["properties"]["inDefaultLayer"]
            for f in self.viewer.get(f"{self.url}/footprints").json()["features"]
            if f["properties"]["kind"] == "tile"
        }
        self.assertEqual({"Small_1_1.laz": False, "Big_1_1.laz": True, "Big_1_2.laz": True}, flags)

    def test_deleting_a_tile_derives_layers_and_the_project_crs_again(self) -> None:
        self.upload("Old_1_1.laz", las_bytes(east=330000, size=2000))
        self.upload("Old_1_2.laz", las_bytes(east=332000, size=2000))
        new = self.upload("New_1_1.laz", las_bytes(epsg=7856, east=340000, size=1000)).json()
        old_tile = next(t for t in self.list() if t["filename"] == "Old_1_2.laz")
        self.assertEqual(2, len(self.project()["layers"]))

        self.alice.delete(f"{self.url}/tiles/{old_tile['id']}")
        self.alice.delete(f"{self.url}/tiles/{self.list()[0]['id']}")

        project = self.project()
        self.assertEqual(["New"], [layer["label"] for layer in project["layers"]])
        self.assertEqual(project["layers"][0]["id"], project["defaultLayerId"])
        self.assertEqual("EPSG:7856", project["crs"])
        remaining = self.list()
        self.assertEqual([new["id"]], [t["id"] for t in remaining])
        self.assertTrue(remaining[0]["crsMatchesProject"])

    def test_a_name_of_only_tile_codes_is_keyed_by_crs_and_header_year(self) -> None:
        self.upload("3026160_56.laz", las_bytes(creation_year=2013))
        self.upload("3026162_56.laz", las_bytes(east=332000, creation_year=2013))
        self.upload("3026164_56.laz", las_bytes(east=334000, creation_year=2018))

        labels = [layer["label"] for layer in self.project()["layers"]]

        self.assertEqual(["EPSG:28356-2013", "EPSG:28356-2018"], labels)

    def test_an_empty_project_has_no_layers(self) -> None:
        project = self.project()

        self.assertEqual([], project["layers"])
        self.assertIsNone(project["defaultLayerId"])

    def test_delete_removes_the_file_and_recomputes_overlaps(self) -> None:
        a = self.upload("a.laz", las_bytes()).json()
        b = self.upload("b.laz", las_bytes(east=331000)).json()

        response = self.alice.delete(f"{self.url}/tiles/{b['id']}")

        self.assertEqual(204, response.status_code)
        self.assertEqual([f"{a['id']}.laz"], [p.name for p in self.stored_files()])
        remaining = self.list()
        self.assertEqual([a["id"]], [t["id"] for t in remaining])
        self.assertEqual([], remaining[0]["overlaps"])
        self.assertEqual(1, self.project()["tileCount"])

    def test_deleting_the_last_tile_resets_the_project_crs(self) -> None:
        a = self.upload("a.laz", las_bytes()).json()
        b = self.upload("b.laz", las_bytes(east=340000)).json()

        self.alice.delete(f"{self.url}/tiles/{a['id']}")
        self.assertEqual("EPSG:28356", self.project()["crs"])
        self.alice.delete(f"{self.url}/tiles/{b['id']}")

        self.assertIsNone(self.project()["crs"])
        self.assertEqual(0, self.project()["tileCount"])
        # A new first tile may set another CRS.
        again = self.upload("c.laz", las_bytes(epsg=7856)).json()
        self.assertTrue(again["crsMatchesProject"])
        self.assertEqual("EPSG:7856", self.project()["crs"])

    def test_deleting_an_unknown_tile_is_not_found(self) -> None:
        response = self.alice.delete(f"{self.url}/tiles/tile_nope")

        self.assertEqual(404, response.status_code)
        self.assertEqual("NOT_FOUND", response.json()["error"]["code"])

    def test_a_viewer_can_read_but_not_write(self) -> None:
        tile = self.upload("a.laz", las_bytes()).json()

        post = self.upload("b.laz", las_bytes(east=340000), client=self.viewer)
        delete = self.viewer.delete(f"{self.url}/tiles/{tile['id']}")

        self.assertEqual(403, post.status_code)
        self.assertEqual("FORBIDDEN", post.json()["error"]["code"])
        self.assertEqual(403, delete.status_code)
        self.assertEqual(200, self.viewer.get(f"{self.url}/tiles").status_code)
        self.assertEqual(200, self.viewer.get(f"{self.url}/footprints").status_code)
        self.assertEqual(1, len(self.list()))

    def test_writes_need_the_project_lock(self) -> None:
        tile = self.upload("a.laz", las_bytes()).json()

        post = self.upload("b.laz", las_bytes(east=340000), client=self.bob)
        delete = self.bob.delete(f"{self.url}/tiles/{tile['id']}")

        for response in (post, delete):
            self.assertEqual(409, response.status_code)
            error = response.json()["error"]
            self.assertEqual("LOCKED", error["code"])
            self.assertEqual("alice", error["details"]["heldBy"])
        self.assertEqual(1, len(self.list()))
        self.assertEqual(1, len(self.stored_files()))

    def test_an_unknown_project_is_not_found(self) -> None:
        for path in ("/api/projects/prj_x/tiles", "/api/projects/prj_x/footprints"):
            with self.subTest(path=path):
                self.assertEqual(404, self.viewer.get(path).status_code)

    def test_deleting_the_project_removes_tiles_and_files(self) -> None:
        self.upload("a.laz", las_bytes())
        self.upload("b.laz", las_bytes(east=340000))
        self.assertEqual(2, len(self.stored_files()))

        self.assertEqual(204, self.alice.delete(self.url).status_code)

        self.assertFalse((self.root / "projects" / self.project_id).exists())
        with closing(sqlite3.connect(self.root / "app.db")) as connection:
            count = connection.execute("SELECT COUNT(*) FROM tiles").fetchone()[0]
        self.assertEqual(0, count)


if __name__ == "__main__":
    unittest.main()
