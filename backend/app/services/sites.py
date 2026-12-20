from __future__ import annotations

import json
import math
import sqlite3
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from functools import lru_cache
from typing import Any
from uuid import uuid4

from pyproj import Transformer
from pyproj.exceptions import CRSError, ProjError

from app.core.clock import to_iso
from app.core.errors import ConflictError, InvalidRequestError, NotFoundError
from app.db import transaction
from app.services import tiles as tiles_service
from app.services.crop_polygon import CropPolygonError, overlaps_bounds, validate_ring
from app.services.footprints import _area, _clip, _counter_clockwise
from app.services.las_metadata import LasBounds
from app.services.recipe import empty_recipe
from app.services.tiles import Tile

Ring = list[list[float]]


@dataclass(frozen=True, slots=True)
class Site:
    id: str
    project_id: str
    layer_id: str
    name: str
    crs: str
    polygon_wgs84: Ring
    polygon_crs: Ring
    recipe: dict[str, Any]
    dataset_id: str | None
    status: str
    error: str | None
    point_count: int | None
    bounds: LasBounds | None
    tile_ids: list[str]
    created_by: str
    created_at: str
    updated_at: str
    note: str | None = None


_SELECT = (
    "SELECT s.*, u.username AS created_by_name FROM sites s JOIN users u ON u.id = s.created_by"
)


def _site(row: sqlite3.Row) -> Site:
    bounds = json.loads(row["bounds"]) if row["bounds"] else None
    return Site(
        id=row["id"],
        project_id=row["project_id"],
        layer_id=row["layer_id"],
        name=row["name"],
        crs=row["crs"],
        polygon_wgs84=json.loads(row["polygon_wgs84"]),
        polygon_crs=json.loads(row["polygon_crs"]),
        recipe=json.loads(row["recipe"]),
        dataset_id=row["dataset_id"],
        status=row["status"],
        error=row["error"],
        point_count=row["point_count"],
        bounds=LasBounds(**bounds) if bounds else None,
        tile_ids=json.loads(row["tile_ids"]),
        created_by=row["created_by_name"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        note=row["note"] if "note" in row.keys() else None,
    )


def list_sites(connection: sqlite3.Connection, project_id: str) -> list[Site]:
    rows = connection.execute(
        f"{_SELECT} WHERE s.project_id = ? ORDER BY s.created_at, s.rowid", (project_id,)
    ).fetchall()
    return [_site(row) for row in rows]


def find_site(connection: sqlite3.Connection, site_id: str) -> Site | None:
    row = connection.execute(f"{_SELECT} WHERE s.id = ?", (site_id,)).fetchone()
    return _site(row) if row else None


def get_site(connection: sqlite3.Connection, site_id: str) -> Site:
    site = find_site(connection, site_id)
    if site is None:
        raise NotFoundError("Site not found")
    return site


@lru_cache(maxsize=32)
def _from_wgs84(crs: str) -> Transformer:
    return Transformer.from_crs("EPSG:4326", crs, always_xy=True)


def _closed(ring: Sequence[Sequence[float]]) -> Ring:
    points = [[float(x), float(y)] for x, y in ring]
    return [*points, points[0]]


def project_polygon(polygon: Sequence[Sequence[float]], crs: str) -> tuple[Ring, Ring]:
    """Validate a WGS84 ring from the map and reproject each vertex into `crs`.

    Returns both closed rings (WGS84, CRS). Errors are 422 VALIDATION_ERROR on
    body.polygon."""
    where = ["body", "polygon"]
    try:
        ring = validate_ring(polygon)
    except CropPolygonError as exc:
        raise InvalidRequestError(where, str(exc)) from exc
    if not all(-180 <= lon <= 180 and -90 <= lat <= 90 for lon, lat in ring):
        raise InvalidRequestError(where, "Vertices must be [lon, lat] in degrees (WGS84)")
    try:
        transformer = _from_wgs84(crs)
        projected = [list(transformer.transform(lon, lat)) for lon, lat in ring]
    except (CRSError, ProjError) as exc:
        raise InvalidRequestError(where, f"The polygon cannot be converted to {crs}") from exc
    if not all(math.isfinite(value) for point in projected for value in point):
        raise InvalidRequestError(where, f"The polygon cannot be converted to {crs}")
    try:
        validate_ring(projected)
    except CropPolygonError as exc:
        raise InvalidRequestError(where, f"{exc} (in {crs})") from exc
    return _closed(ring), _closed(projected)


def intersecting_tiles(ring: Sequence[Sequence[float]], tiles: Sequence[Tile]) -> list[Tile]:
    """The tiles whose XY bounds share an area with the ring (same CRS)."""
    points = [(float(x), float(y)) for x, y in ring[:-1]]
    return [tile for tile in tiles if overlaps_bounds(points, tile.bounds)]


def _layer_tiles(
    connection: sqlite3.Connection, project_id: str, layer_id: str | None
) -> tuple[str, list[Tile]]:
    """The requested layer (the default layer when None) and its tiles."""
    if layer_id is None:
        _, layer_id = tiles_service.layer_summaries(connection, project_id)
        if layer_id is None:
            raise InvalidRequestError(["body", "polygon"], "Upload tiles before drawing a site")
    members = [
        tile
        for tile in tiles_service.list_tiles(connection, project_id)
        if tile.layer_id == layer_id
    ]
    if not members:
        raise InvalidRequestError(["body", "layerId"], "This project has no such layer")
    return layer_id, members


def _require_tiles(ring: Ring, tiles: Sequence[Tile], label: str) -> None:
    if not intersecting_tiles(ring, tiles):
        raise InvalidRequestError(
            ["body", "polygon"],
            f"The site does not overlap any tile of the survey layer {label}",
        )


def _name_taken(
    connection: sqlite3.Connection, project_id: str, name: str, except_id: str | None = None
) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sites WHERE project_id = ? AND name = ? COLLATE NOCASE AND id IS NOT ?",
        (project_id, name, except_id),
    ).fetchone()
    return row is not None


def _name_conflict(name: str) -> ConflictError:
    return ConflictError(f"A site named {name} already exists in this project")


def create_site(
    connection: sqlite3.Connection,
    project_id: str,
    name: str,
    polygon: Sequence[Sequence[float]],
    layer_id: str | None,
    user_id: str,
    now: datetime,
) -> Site:
    layer_id, members = _layer_tiles(connection, project_id, layer_id)
    crs = members[0].crs
    ring_wgs84, ring_crs = project_polygon(polygon, crs)
    _require_tiles(ring_crs, members, members[0].layer_label)
    site_id = f"site_{uuid4().hex}"
    with transaction(connection):
        if _name_taken(connection, project_id, name):
            raise _name_conflict(name)
        connection.execute(
            "INSERT INTO sites (id, project_id, layer_id, name, crs, polygon_wgs84, "
            "polygon_crs, recipe, dataset_id, status, error, point_count, bounds, "
            "tile_ids, created_by, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, 'empty', NULL, NULL, NULL, '[]', ?, ?, ?)",
            (
                site_id,
                project_id,
                layer_id,
                name,
                crs,
                json.dumps(ring_wgs84),
                json.dumps(ring_crs),
                json.dumps(empty_recipe()),
                user_id,
                to_iso(now),
                to_iso(now),
            ),
        )
        _touch_project(connection, project_id, now)
    return get_site(connection, site_id)


def update_site(
    connection: sqlite3.Connection,
    site: Site,
    now: datetime,
    name: str | None = None,
    polygon: Sequence[Sequence[float]] | None = None,
    recipe: dict[str, Any] | None = None,
    note: str | None = None,
) -> Site:
    """Rename, move, annotate (`note`, "" clears it) or change the recipe of a site. A new polygon or recipe makes
    a site with a dataset `stale` (the old dataset stays viewable) and one
    without a dataset `empty`; a site that is building stays `building`, and
    the build marks it stale when it finishes."""
    changes: dict[str, Any] = {}
    if name is not None and name != site.name:
        changes["name"] = name
    if polygon is not None:
        tiles = build_tiles(connection, site, check_layer=True)[1]
        ring_wgs84, ring_crs = project_polygon(polygon, site.crs)
        _require_tiles(ring_crs, tiles, tiles[0].layer_label)
        if ring_crs != site.polygon_crs:
            changes["polygon_wgs84"] = json.dumps(ring_wgs84)
            changes["polygon_crs"] = json.dumps(ring_crs)
    if recipe is not None and recipe != site.recipe:
        changes["recipe"] = json.dumps(recipe)
    if note is not None and (note or None) != site.note:
        changes["note"] = note or None
    if not changes:
        return site
    if site.status != "building" and ("recipe" in changes or "polygon_crs" in changes):
        changes["status"] = "stale" if site.dataset_id else "empty"
        changes["error"] = None
    changes["updated_at"] = to_iso(now)
    with transaction(connection):
        if "name" in changes and _name_taken(connection, site.project_id, name or "", site.id):
            raise _name_conflict(name or "")
        assignments = ", ".join(f"{column} = ?" for column in changes)
        connection.execute(
            f"UPDATE sites SET {assignments} WHERE id = ?", (*changes.values(), site.id)
        )
        _touch_project(connection, site.project_id, now)
    return get_site(connection, site.id)


def delete_site(connection: sqlite3.Connection, site: Site, now: datetime) -> None:
    with transaction(connection):
        # Annotations outlive the site; they just stop pointing at it.
        connection.execute("UPDATE annotations SET site_id = NULL WHERE site_id = ?", (site.id,))
        connection.execute("DELETE FROM sites WHERE id = ?", (site.id,))
        _touch_project(connection, site.project_id, now)


def _touch_project(connection: sqlite3.Connection, project_id: str, now: datetime) -> None:
    connection.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (to_iso(now), project_id))


def build_tiles(
    connection: sqlite3.Connection, site: Site, check_layer: bool = False
) -> tuple[str, list[Tile]]:
    """The site's layer id and its tiles. Layer ids are derived from the first
    tile of a layer, so they change when that tile is deleted; the layer is then
    found again through the tiles of the last build."""
    tiles = tiles_service.list_tiles(connection, site.project_id)
    layer_id = site.layer_id
    members = [tile for tile in tiles if tile.layer_id == layer_id]
    if not members and site.tile_ids:
        previous = {tile.layer_id for tile in tiles if tile.id in site.tile_ids}
        if len(previous) == 1:
            layer_id = previous.pop()
            members = [tile for tile in tiles if tile.layer_id == layer_id]
    if not members:
        # Never built (no tiles to follow): the survey in the site's CRS it covers most.
        covering: dict[str, int] = {}
        for tile in intersecting_tiles(site.polygon_crs, [t for t in tiles if t.crs == site.crs]):
            covering[tile.layer_id] = covering.get(tile.layer_id, 0) + 1
        if covering:
            layer_id = max(covering, key=lambda layer: covering[layer])
            members = [tile for tile in tiles if tile.layer_id == layer_id]
    if not members:
        message = "The survey layer of this site has no tiles any more"
        if check_layer:
            raise InvalidRequestError(["body", "polygon"], message)
        raise ConflictError(message)
    return layer_id, members


def mark_stale_after_tile_removed(
    connection: sqlite3.Connection, project_id: str, tile_id: str, now: datetime
) -> int:
    """A deleted tile leaves the sites built from it out of date: `ready` sites
    become `stale` (their dataset stays viewable until rebuilt). Returns the count."""
    stamp = to_iso(now)
    changed = 0
    with transaction(connection):
        for site in list_sites(connection, project_id):
            if tile_id in site.tile_ids and site.status == "ready":
                connection.execute(
                    "UPDATE sites SET status = 'stale', updated_at = ? WHERE id = ?",
                    (stamp, site.id),
                )
                changed += 1
    return changed


def mark_building(connection: sqlite3.Connection, site_id: str, now: datetime) -> None:
    with transaction(connection):
        connection.execute(
            "UPDATE sites SET status = 'building', error = NULL, updated_at = ? WHERE id = ?",
            (to_iso(now), site_id),
        )


def finish_build(
    connection: sqlite3.Connection,
    site_id: str,
    started_from: Site,
    layer_id: str,
    dataset_id: str,
    point_count: int,
    bounds: LasBounds,
    tile_ids: list[str],
    now: datetime,
) -> Site | None:
    """Point the site at its new dataset. The site ends `ready`, or `stale` when
    its polygon or recipe changed while it was building. Returns the site as it
    was before (its `dataset_id` is the dataset to delete now), or None when the
    site no longer exists."""
    with transaction(connection):
        current = find_site(connection, site_id)
        if current is None:
            return None
        changed = (
            current.recipe != started_from.recipe or current.polygon_crs != started_from.polygon_crs
        )
        connection.execute(
            "UPDATE sites SET dataset_id = ?, point_count = ?, bounds = ?, tile_ids = ?, "
            "layer_id = ?, status = ?, error = NULL, updated_at = ? WHERE id = ?",
            (
                dataset_id,
                point_count,
                json.dumps(asdict(bounds)),
                json.dumps(tile_ids),
                layer_id,
                "stale" if changed else "ready",
                to_iso(now),
                site_id,
            ),
        )
    return current


def fail_build(connection: sqlite3.Connection, site_id: str, message: str, now: datetime) -> None:
    with transaction(connection):
        connection.execute(
            "UPDATE sites SET status = 'failed', error = ?, updated_at = ? WHERE id = ?",
            (message, to_iso(now), site_id),
        )


def mark_interrupted(connection: sqlite3.Connection, now: datetime) -> int:
    """At startup: every site left `building` by a stopped process is `failed`."""
    with transaction(connection):
        return connection.execute(
            "UPDATE sites SET status = 'failed', error = 'interrupted', updated_at = ? "
            "WHERE status = 'building'",
            (to_iso(now),),
        ).rowcount


def project_dataset_ids(connection: sqlite3.Connection, project_id: str) -> list[str]:
    rows = connection.execute(
        "SELECT dataset_id FROM sites WHERE project_id = ? AND dataset_id IS NOT NULL",
        (project_id,),
    ).fetchall()
    return [row[0] for row in rows]


def site_using_dataset(connection: sqlite3.Connection, dataset_id: str) -> str | None:
    """The id of the site whose working dataset this is, if any."""
    row = connection.execute("SELECT id FROM sites WHERE dataset_id = ?", (dataset_id,)).fetchone()
    return row["id"] if row else None


def project_site_ids(connection: sqlite3.Connection, project_id: str) -> list[str]:
    rows = connection.execute("SELECT id FROM sites WHERE project_id = ?", (project_id,)).fetchall()
    return [row[0] for row in rows]


@dataclass(frozen=True, slots=True)
class SizeEstimate:
    """What a build of the site would hold before its recipe: the points of every tile of
    its survey, in proportion to the part of the tile the site covers."""

    points: int
    tiles: int
    area_m2: float


def estimate_size(connection: sqlite3.Connection, site: Site) -> SizeEstimate:
    _, tiles = build_tiles(connection, site)
    ring = _counter_clockwise([list(p) for p in site.polygon_crs])
    points = 0.0
    used = 0
    for tile in intersecting_tiles(site.polygon_crs, tiles):
        b = tile.bounds
        rect = [(b.minX, b.minY), (b.maxX, b.minY), (b.maxX, b.maxY), (b.minX, b.maxY)]
        tile_area = (b.maxX - b.minX) * (b.maxY - b.minY)
        covered = abs(_area(_clip(ring, rect))) if tile_area > 0 else 0.0
        if covered <= 0:
            continue
        used += 1
        points += tile.point_count * min(1.0, covered / tile_area)
    return SizeEstimate(round(points), used, abs(_area(ring)))
