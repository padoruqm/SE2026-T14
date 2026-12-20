"""Lines and polygons of measurement annotations: vertex checks, the
measurements (lengths, height differences, slopes, area, perimeter) in the
annotation's projected CRS, and WKT. Pure functions, no database."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any, Literal

from app.services.crop_polygon import CropPolygonError, validate_ring

Kind = Literal["point", "line", "polygon"]
Vertex = tuple[float, float, float | None]

MAX_VERTICES = 1000


class GeometryError(ValueError):
    """The vertices cannot be used; the message is safe to show."""


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise GeometryError("Coordinates must be finite numbers")
    try:
        number = float(value)
    except OverflowError as exc:
        raise GeometryError("Coordinates must be finite numbers") from exc
    if not math.isfinite(number):
        raise GeometryError("Coordinates must be finite numbers")
    return number


def parse_vertices(values: Sequence[Sequence[Any]], with_z: bool) -> list[Vertex]:
    """`[[x, y], [x, y, z|null], ...]` (or `[[lon, lat], ...]` when `with_z` is
    false) as tuples; consecutive repeats are dropped (the first z is kept)."""
    if len(values) > MAX_VERTICES + 1:
        raise GeometryError(f"At most {MAX_VERTICES} vertices")
    vertices: list[Vertex] = []
    for value in values:
        if not isinstance(value, (list, tuple)) or len(value) not in ((2, 3) if with_z else (2,)):
            raise GeometryError(
                "Each vertex must be [x, y] or [x, y, z]"
                if with_z
                else "Each vertex must be [lon, lat]"
            )
        x, y = _number(value[0]), _number(value[1])
        z = _number(value[2]) if len(value) == 3 and value[2] is not None else None
        if not vertices or (x, y) != vertices[-1][:2]:
            vertices.append((x, y, z))
    return vertices


def check_shape(kind: Kind, vertices: list[Vertex]) -> list[Vertex]:
    """A line needs two distinct vertices, a polygon three, an area and no
    self-intersection (`validate_ring`); a closing vertex equal to the first is
    dropped. At most MAX_VERTICES."""
    if kind == "polygon" and len(vertices) > 1 and vertices[0][:2] == vertices[-1][:2]:
        vertices = vertices[:-1]
    if len(vertices) > MAX_VERTICES:
        raise GeometryError(f"At most {MAX_VERTICES} vertices")
    if kind == "line":
        if len(vertices) < 2:
            raise GeometryError("A line needs at least two distinct vertices")
        return vertices
    try:
        validate_ring([(x, y) for x, y, _ in vertices])
    except CropPolygonError as exc:
        raise GeometryError(str(exc)) from exc
    return vertices


def _round(value: float | None, digits: int = 4) -> float | None:
    return None if value is None else round(value, digits)


def _segment(a: Vertex, b: Vertex) -> dict[str, float | None]:
    horizontal = math.hypot(b[0] - a[0], b[1] - a[1])
    dz = None if a[2] is None or b[2] is None else b[2] - a[2]
    return {
        "length2d": _round(horizontal),
        "length3d": None if dz is None else _round(math.hypot(horizontal, dz)),
        "dz": _round(dz),
        "slopeDeg": None if dz is None else _round(math.degrees(math.atan2(dz, horizontal))),
        "slopePercent": None if dz is None or horizontal == 0 else _round(100 * dz / horizontal),
    }


def signed_area(vertices: Sequence[Vertex]) -> float:
    """Shoelace area of the closed ring in the XY plane; positive when CCW."""
    total = 0.0
    origin_x, origin_y = vertices[0][0], vertices[0][1]
    for index, (x1, y1, _) in enumerate(vertices):
        x2, y2, _ = vertices[(index + 1) % len(vertices)]
        # Relative to the first vertex: survey coordinates are large, products lose digits.
        total += (x1 - origin_x) * (y2 - origin_y) - (x2 - origin_x) * (y1 - origin_y)
    return total / 2


def measurements(kind: Kind, vertices: list[Vertex], unit: str) -> dict[str, Any] | None:
    """What the measure tool shows, computed in the CRS (projected, so lengths
    are in `unit`). Lines: per segment and totals; 3D values are null when a
    vertex has no z. Polygons: horizontal area and perimeter (closed ring)."""
    if kind == "point":
        return None
    ring = kind == "polygon"
    pairs = list(zip(vertices, vertices[1:] + (vertices[:1] if ring else [])))
    segments = [_segment(a, b) for a, b in pairs]
    has_z = all(z is not None for _, _, z in vertices)
    length2d = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in pairs)
    length3d = (
        sum(math.dist(a, b) for a, b in pairs) if has_z else None  # type: ignore[arg-type]
    )
    result: dict[str, Any] = {"unit": unit, "vertexCount": len(vertices)}
    if ring:
        result.update(
            area=_round(abs(signed_area(vertices))),
            perimeter=_round(length2d),
            perimeter3d=_round(length3d),
        )
    else:
        first, last = vertices[0][2], vertices[-1][2]
        result.update(
            length2d=_round(length2d),
            length3d=_round(length3d),
            heightDiff=None if first is None or last is None else _round(last - first),
            segments=segments,
        )
    return result


def counter_clockwise(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """The ring turned counter-clockwise (as KML wants for outer boundaries)."""
    vertices = [(x, y, None) for x, y in points]
    return points if signed_area(vertices) >= 0 else points[::-1]


def _number_text(value: float) -> str:
    return repr(float(value))


def wkt(kind: Kind, vertices: Sequence[Vertex]) -> str:
    """WKT in the annotation's CRS; `Z` only when every vertex has a z."""
    has_z = all(z is not None for _, _, z in vertices)
    tag = " Z" if has_z else ""

    def coordinates(items: Sequence[Vertex]) -> str:
        return ", ".join(
            " ".join(_number_text(v) for v in ((x, y, z) if has_z else (x, y)))  # type: ignore[misc]
            for x, y, z in items
        )

    if kind == "point":
        return f"POINT{tag} ({coordinates(vertices[:1])})"
    if kind == "line":
        return f"LINESTRING{tag} ({coordinates(vertices)})"
    return f"POLYGON{tag} (({coordinates([*vertices, vertices[0]])}))"
