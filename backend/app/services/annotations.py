from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Any
from uuid import uuid4

from pyproj import CRS, Transformer
from pyproj.exceptions import CRSError, ProjError

from app.core.clock import to_iso
from app.core.errors import InvalidRequestError, NotFoundError, ProjectCrsRequiredError
from app.db import transaction
from app.services import annotation_geometry as geometry
from app.services.annotation_geometry import GeometryError, Kind, Vertex
from app.services.auth import User

AttributeValue = str | int | float | bool | None

WGS84 = "EPSG:4326"


@dataclass(frozen=True, slots=True)
class Annotation:
    id: str
    project_id: str
    site_id: str | None
    title: str
    note: str
    lon: float
    lat: float
    x: float
    y: float
    z: float | None
    crs: str
    attributes: dict[str, AttributeValue]
    created_by: str
    created_at: str
    updated_at: str
    kind: Kind = "point"
    # Lines and polygons: [x, y, z|None] in `crs` and [lon, lat]; None for points.
    points: list[list[float | None]] | None = None
    lonlat: list[list[float]] | None = None
    measurements: dict[str, Any] | None = None

    def vertices(self) -> list[Vertex]:
        """The vertices in `crs`: the geometry, or the point itself."""
        if self.points:
            return [(p[0], p[1], p[2] if len(p) > 2 else None) for p in self.points]  # type: ignore[misc]
        return [(self.x, self.y, self.z)]


@dataclass(frozen=True, slots=True)
class Shape:
    """A line or polygon ready to store: vertices in `crs` and in WGS84."""

    kind: Kind
    crs: str
    vertices: list[Vertex]
    lonlat: list[tuple[float, float]]
    measurements: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Position:
    """Where an annotation is: lon/lat in WGS84 and x/y(/z) in `crs`."""

    crs: str
    lon: float
    lat: float
    x: float
    y: float
    z: float | None


_SELECT = (
    "SELECT a.id, a.project_id, a.site_id, a.title, a.note, a.lon, a.lat, a.x, a.y, "
    "a.z, a.crs, a.attributes, u.username AS created_by, a.created_at, a.updated_at, "
    "a.kind, a.geometry, a.geometry_wgs84, a.measurements "
    "FROM annotations a JOIN users u ON u.id = a.created_by"
)


def _annotation(row: sqlite3.Row) -> Annotation:
    return Annotation(
        id=row["id"],
        project_id=row["project_id"],
        site_id=row["site_id"],
        title=row["title"],
        note=row["note"],
        lon=row["lon"],
        lat=row["lat"],
        x=row["x"],
        y=row["y"],
        z=row["z"],
        crs=row["crs"],
        attributes=json.loads(row["attributes"]),
        created_by=row["created_by"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        kind=row["kind"],
        points=json.loads(row["geometry"]) if row["geometry"] else None,
        lonlat=json.loads(row["geometry_wgs84"]) if row["geometry_wgs84"] else None,
        measurements=json.loads(row["measurements"]) if row["measurements"] else None,
    )


@lru_cache(maxsize=32)
def _transformer(source: str, target: str) -> Transformer:
    return Transformer.from_crs(source, target, always_xy=True)


def normalize_crs(text: str) -> str:
    """The CRS as `AUTHORITY:CODE` when it has one (`epsg:28356` gives
    `EPSG:28356`), else the text as given. 422 when pyproj does not know it, or
    it is not a projected or geographic CRS."""
    location = ["body", "crs"]
    try:
        crs = CRS.from_user_input(text)
        _transformer(crs.to_wkt(), WGS84)
    except (CRSError, ProjError, TypeError, ValueError) as exc:
        raise InvalidRequestError(location, f"Unknown coordinate system: {text}") from exc
    if not (crs.is_projected or crs.is_geographic):
        raise InvalidRequestError(location, "Use a projected or geographic coordinate system")
    authority = crs.to_authority()
    return f"{authority[0]}:{authority[1]}" if authority else text


def _finite(*values: float) -> bool:
    return all(math.isfinite(value) for value in values)


def _from_lon_lat(crs: str, lon: float, lat: float, z: float | None) -> Position:
    try:
        x, y = _transformer(WGS84, crs).transform(lon, lat)
    except (CRSError, ProjError) as exc:
        raise InvalidRequestError(["body", "lon"], f"Cannot convert to {crs}") from exc
    if not _finite(x, y):
        raise InvalidRequestError(["body", "lon"], f"The position is outside the area of {crs}")
    return Position(crs, lon, lat, x, y, z)


def _from_x_y(crs: str, x: float, y: float, z: float | None) -> Position:
    try:
        lon, lat = _transformer(crs, WGS84).transform(x, y)
    except (CRSError, ProjError) as exc:
        raise InvalidRequestError(["body", "x"], f"Cannot convert from {crs}") from exc
    if not (_finite(lon, lat) and -180 <= lon <= 180 and -90 <= lat <= 90):
        raise InvalidRequestError(["body", "x"], f"The position is outside the area of {crs}")
    return Position(crs, lon, lat, x, y, z)


def _pair(fields: dict[str, Any], first: str, second: str) -> bool:
    """True when both names are given; 422 when only one is."""
    has_first, has_second = fields.get(first) is not None, fields.get(second) is not None
    if has_first != has_second:
        missing = second if has_first else first
        given = first if has_first else second
        raise InvalidRequestError(["body", missing], f"{missing} is required with {given}")
    return has_first


def locate(fields: dict[str, Any], crs: str | None) -> Position:
    """Fill the missing pair of a position. `fields` holds lon/lat or x/y (and
    optionally z) as sent; `crs` is the CRS of x/y (the request's, else the
    project's). 409 CRS_REQUIRED when it is None."""
    by_lon_lat = _pair(fields, "lon", "lat")
    by_x_y = _pair(fields, "x", "y")
    if by_lon_lat and by_x_y:
        raise InvalidRequestError(["body", "x"], "Give either lon and lat, or x and y, not both")
    if not (by_lon_lat or by_x_y):
        raise InvalidRequestError(["body", "lon"], "Give either lon and lat, or x and y")
    if crs is None:
        raise ProjectCrsRequiredError()
    z = fields.get("z")
    if by_lon_lat:
        return _from_lon_lat(crs, fields["lon"], fields["lat"], z)
    return _from_x_y(crs, fields["x"], fields["y"], z)


@lru_cache(maxsize=32)
def linear_unit(crs: str) -> str | None:
    """The unit of a projected CRS's easting ("m" for metres), None when the
    CRS is not projected."""
    parsed = CRS.from_user_input(crs)
    if not parsed.is_projected:
        return None
    name = parsed.axis_info[0].unit_name if parsed.axis_info else "metre"
    return "m" if name in ("metre", "meter") else name


_POSITION_FIELDS = ("lon", "lat", "x", "y", "z")


def make_shape(kind: Kind, fields: dict[str, Any], crs: str | None) -> Shape:
    """A line or polygon from `points` ([x, y, z|null] in `crs`) or `lonlat`
    ([lon, lat], a map drawing; z unknown). Both, neither, or a single
    position field alongside are 422; so is a CRS that is not projected."""
    by_points = fields.get("points") is not None
    by_lonlat = fields.get("lonlat") is not None
    if by_points == by_lonlat:
        raise InvalidRequestError(
            ["body", "points"], "Give the vertices either in points or in lonlat"
        )
    for name in _POSITION_FIELDS:
        if fields.get(name) is not None:
            raise InvalidRequestError(
                ["body", name], "A line or polygon takes its vertices in points or lonlat"
            )
    if crs is None:
        raise ProjectCrsRequiredError()
    unit = linear_unit(crs)
    if unit is None:
        raise InvalidRequestError(
            ["body", "crs"],
            f"Lines and polygons are measured in a projected CRS; {crs} is not projected",
        )
    location = ["body", "points" if by_points else "lonlat"]
    try:
        parsed = geometry.parse_vertices(fields["points" if by_points else "lonlat"], by_points)
        if by_points:
            vertices = parsed
            lonlat = [_to_lon_lat(crs, x, y, location) for x, y, _ in vertices]
        else:
            lonlat = [(lon, lat) for lon, lat, _ in parsed]
            for lon, lat in lonlat:
                if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                    raise GeometryError("Longitudes are -180 to 180, latitudes -90 to 90")
            vertices = [(*_to_x_y(crs, lon, lat, location), None) for lon, lat in lonlat]
        vertices = geometry.check_shape(kind, vertices)
    except GeometryError as exc:
        raise InvalidRequestError(location, str(exc)) from exc
    lonlat = lonlat[: len(vertices)]
    return Shape(kind, crs, vertices, lonlat, geometry.measurements(kind, vertices, unit) or {})


def _to_lon_lat(crs: str, x: float, y: float, location: list[str]) -> tuple[float, float]:
    try:
        lon, lat = _transformer(crs, WGS84).transform(x, y)
    except (CRSError, ProjError) as exc:
        raise InvalidRequestError(location, f"Cannot convert from {crs}") from exc
    if not (_finite(lon, lat) and -180 <= lon <= 180 and -90 <= lat <= 90):
        raise InvalidRequestError(location, f"A vertex is outside the area of {crs}")
    return lon, lat


def _to_x_y(crs: str, lon: float, lat: float, location: list[str]) -> tuple[float, float]:
    try:
        x, y = _transformer(WGS84, crs).transform(lon, lat)
    except (CRSError, ProjError) as exc:
        raise InvalidRequestError(location, f"Cannot convert to {crs}") from exc
    if not _finite(x, y):
        raise InvalidRequestError(location, f"A vertex is outside the area of {crs}")
    return x, y


def _shape_columns(shape: Shape | None) -> tuple[str | None, str | None, str | None]:
    if shape is None:
        return None, None, None
    return (
        json.dumps([[x, y, z] for x, y, z in shape.vertices]),
        json.dumps([[lon, lat] for lon, lat in shape.lonlat]),
        json.dumps(shape.measurements),
    )


def _shape_anchor(shape: Shape) -> Position:
    """The first vertex stands for the shape in x/y/z/lon/lat."""
    x, y, z = shape.vertices[0]
    lon, lat = shape.lonlat[0]
    return Position(shape.crs, lon, lat, x, y, z)


def _kind(fields: dict[str, Any], default: Kind) -> Kind:
    kind = fields.get("kind")
    return default if kind is None else kind


def _no_geometry(fields: dict[str, Any]) -> None:
    for name in ("points", "lonlat"):
        if fields.get(name) is not None:
            raise InvalidRequestError(
                ["body", name], "A point annotation takes lon and lat, or x and y"
            )


def check_site(connection: sqlite3.Connection, project_id: str, site_id: str) -> None:
    """422 unless the site belongs to the project."""
    row = connection.execute(
        "SELECT 1 FROM sites WHERE id = ? AND project_id = ?", (site_id, project_id)
    ).fetchone()
    if row is None:
        raise InvalidRequestError(["body", "siteId"], "No such site in this project")


def _project_crs(connection: sqlite3.Connection, project_id: str) -> str | None:
    row = connection.execute("SELECT crs FROM projects WHERE id = ?", (project_id,)).fetchone()
    if row is None:
        raise NotFoundError("Project not found")
    return row["crs"]


def list_annotations(connection: sqlite3.Connection, project_id: str) -> list[Annotation]:
    rows = connection.execute(
        f"{_SELECT} WHERE a.project_id = ? ORDER BY a.created_at, a.rowid", (project_id,)
    ).fetchall()
    return [_annotation(row) for row in rows]


def get_annotation(connection: sqlite3.Connection, annotation_id: str) -> Annotation:
    row = connection.execute(f"{_SELECT} WHERE a.id = ?", (annotation_id,)).fetchone()
    if row is None:
        raise NotFoundError("Annotation not found")
    return _annotation(row)


def create_annotation(
    connection: sqlite3.Connection,
    project_id: str,
    user: User,
    now: datetime,
    fields: dict[str, Any],
) -> Annotation:
    """`fields` is the validated request body (title, note, lon, lat, x, y, z,
    crs, siteId, attributes; absent or None when not given)."""
    crs_text = fields.get("crs")
    crs = normalize_crs(crs_text) if crs_text is not None else _project_crs(connection, project_id)
    kind = _kind(fields, "point")
    shape: Shape | None = None
    if kind == "point":
        _no_geometry(fields)
        position = locate(fields, crs)
    else:
        shape = make_shape(kind, fields, crs)
        position = _shape_anchor(shape)
    geometry_json, wgs84_json, measurements_json = _shape_columns(shape)
    site_id = fields.get("siteId")
    if site_id is not None:
        check_site(connection, project_id, site_id)
    annotation_id = f"ann_{uuid4().hex}"
    stamp = to_iso(now)
    with transaction(connection):
        connection.execute(
            "INSERT INTO annotations (id, project_id, site_id, x, y, z, crs, lon, lat, "
            "title, note, attributes, created_by, created_at, updated_at, kind, geometry, "
            "geometry_wgs84, measurements) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                annotation_id,
                project_id,
                site_id,
                position.x,
                position.y,
                position.z,
                position.crs,
                position.lon,
                position.lat,
                fields["title"],
                fields.get("note") or "",
                json.dumps(fields.get("attributes") or {}),
                user.id,
                stamp,
                stamp,
                kind,
                geometry_json,
                wgs84_json,
                measurements_json,
            ),
        )
    return get_annotation(connection, annotation_id)


def update_annotation(
    connection: sqlite3.Connection,
    annotation: Annotation,
    now: datetime,
    fields: dict[str, Any],
) -> Annotation:
    """`fields` holds only what the request sent. A move (lon/lat or x/y)
    recomputes the other pair in the annotation's CRS and replaces z (null when
    not sent); z alone changes only the height. Lines and polygons get new
    vertices with `points` or `lonlat` (measurements recomputed). Changing
    `kind` needs the new geometry in the same request."""
    if "title" in fields and fields["title"] is None:
        raise InvalidRequestError(["body", "title"], "The title cannot be removed")
    kind = _kind(fields, annotation.kind)
    reshaped = any(fields.get(name) is not None for name in ("points", "lonlat"))
    moves = any(fields.get(name) is not None for name in ("lon", "lat", "x", "y"))
    if kind != annotation.kind and not (moves if kind == "point" else reshaped):
        raise InvalidRequestError(
            ["body", "kind"], "Send the new position or vertices with a new kind"
        )
    geometry_json, wgs84_json, measurements_json = None, None, None
    if kind != "point":
        if reshaped:
            shape = make_shape(kind, fields, annotation.crs)
            geometry_json, wgs84_json, measurements_json = _shape_columns(shape)
            anchor = _shape_anchor(shape)
            x, y, z, lon, lat = anchor.x, anchor.y, anchor.z, anchor.lon, anchor.lat
        else:
            for name in _POSITION_FIELDS:
                if name in fields:
                    raise InvalidRequestError(
                        ["body", name], "A line or polygon moves with new points or lonlat"
                    )
            x, y, z, lon, lat = (
                annotation.x,
                annotation.y,
                annotation.z,
                annotation.lon,
                annotation.lat,
            )
            geometry_json = json.dumps(annotation.points)
            wgs84_json = json.dumps(annotation.lonlat)
            measurements_json = json.dumps(annotation.measurements)
    elif reshaped:
        _no_geometry(fields)
    if kind == "point" and moves:
        position = locate(fields, annotation.crs)
        x, y, z, lon, lat = position.x, position.y, position.z, position.lon, position.lat
    elif kind == "point":
        x, y, lon, lat = annotation.x, annotation.y, annotation.lon, annotation.lat
        z = fields["z"] if "z" in fields else annotation.z
    title = fields.get("title", annotation.title)
    note = (fields.get("note") or "") if "note" in fields else annotation.note
    attributes = (
        (fields.get("attributes") or {}) if "attributes" in fields else annotation.attributes
    )
    with transaction(connection):
        connection.execute(
            "UPDATE annotations SET x = ?, y = ?, z = ?, lon = ?, lat = ?, title = ?, "
            "note = ?, attributes = ?, updated_at = ?, kind = ?, geometry = ?, "
            "geometry_wgs84 = ?, measurements = ? WHERE id = ?",
            (
                x,
                y,
                z,
                lon,
                lat,
                title,
                note,
                json.dumps(attributes),
                to_iso(now),
                kind,
                geometry_json,
                wgs84_json,
                measurements_json,
                annotation.id,
            ),
        )
    return get_annotation(connection, annotation.id)


def delete_annotation(connection: sqlite3.Connection, annotation_id: str) -> None:
    with transaction(connection):
        connection.execute("DELETE FROM annotations WHERE id = ?", (annotation_id,))
