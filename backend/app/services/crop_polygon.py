from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from fractions import Fraction

from app.services.las_metadata import LasBounds

MAX_POLYGON_VERTICES = 1000

Point = tuple[float, float]
_Exact = tuple[Fraction, Fraction]


class CropPolygonError(ValueError):
    """The requested polygon cannot be used; the message is safe to show.

    `field` names the request field at fault: "polygon" or "zRange".
    """

    def __init__(self, message: str, field: str = "polygon") -> None:
        super().__init__(message)
        self.field = field


def validate_crop_polygon(
    polygon: Sequence[Sequence[float]],
    dataset: LasBounds,
    z_range: Mapping[str, float] | None = None,
) -> list[Point]:
    """Check a crop polygon against the point cloud it is cut from.

    Returns the ring to crop with: without a closing vertex (a last vertex equal to
    the first is accepted and dropped, as in GeoJSON and WKT) and without
    consecutive repeated vertices. The ring must have at least three vertices,
    finite coordinates, no self-intersection (touching included) and an area, and
    must overlap the point cloud's X and Y extent. The same applies to "inside"
    and "outside": a polygon off the point cloud selects nothing either way.
    """
    ring = validate_ring(polygon)
    if not overlaps_bounds(ring, dataset):
        raise CropPolygonError("The polygon does not overlap the point cloud")

    if z_range is not None:
        _validate_z_range(z_range, dataset)
    return ring


def validate_ring(polygon: Sequence[Sequence[float]]) -> list[Point]:
    """The shape checks of `validate_crop_polygon` alone: at least three distinct
    vertices (closing and repeated vertices dropped), at most
    MAX_POLYGON_VERTICES, finite coordinates, an area, no self-intersection."""
    ring = _ring(polygon)
    if len(ring) > MAX_POLYGON_VERTICES:
        raise CropPolygonError(f"The polygon may have at most {MAX_POLYGON_VERTICES} vertices")
    exact = [(Fraction(x), Fraction(y)) for x, y in ring]
    if all(_orientation(exact[0], exact[1], point) == 0 for point in exact[2:]):
        raise CropPolygonError("The polygon has no area")
    if _self_intersects(exact):
        raise CropPolygonError("The polygon must not intersect itself")
    return ring


def overlaps_bounds(ring: Sequence[Point], bounds: LasBounds) -> bool:
    """Whether the ring shares an area (not just an edge) with the XY extent."""
    exact = [(Fraction(x), Fraction(y)) for x, y in ring]
    rectangle = (
        Fraction(bounds.minX),
        Fraction(bounds.minY),
        Fraction(bounds.maxX),
        Fraction(bounds.maxY),
    )
    return _signed_area(_clip_to_rectangle(exact, rectangle)) != 0


def _validate_z_range(z_range: Mapping[str, float], dataset: LasBounds) -> None:
    low, high = z_range["minZ"], z_range["maxZ"]
    if not math.isfinite(low) or not math.isfinite(high):
        raise CropPolygonError("The height range must use finite numbers", "zRange")
    if low > high:
        raise CropPolygonError("minZ must not be greater than maxZ", "zRange")
    if high < dataset.minZ or low > dataset.maxZ:
        raise CropPolygonError("The height range does not overlap the point cloud", "zRange")


def _ring(polygon: Sequence[Sequence[float]]) -> list[Point]:
    ring: list[Point] = []
    for vertex in polygon:
        if len(vertex) != 2:
            raise CropPolygonError("Each polygon vertex must be an [x, y] pair")
        x, y = vertex
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in (x, y)):
            raise CropPolygonError("Polygon coordinates must be finite numbers")
        try:
            point = (float(x), float(y))
        except OverflowError as exc:
            raise CropPolygonError("Polygon coordinates must be finite numbers") from exc
        if not all(math.isfinite(value) for value in point):
            raise CropPolygonError("Polygon coordinates must be finite numbers")
        if not ring or point != ring[-1]:
            ring.append(point)
    if len(ring) > 1 and ring[0] == ring[-1]:
        ring.pop()
    if len(ring) < 3:
        raise CropPolygonError("The polygon needs at least three distinct vertices")
    return ring


def _signed_area(ring: Sequence[_Exact]) -> Fraction:
    total = Fraction(0)
    for index, (x1, y1) in enumerate(ring):
        x2, y2 = ring[(index + 1) % len(ring)]
        total += x1 * y2 - x2 * y1
    return total / 2


def _orientation(a: _Exact, b: _Exact, c: _Exact) -> int:
    cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return (cross > 0) - (cross < 0)


def _on_segment(a: _Exact, b: _Exact, p: _Exact) -> bool:
    return min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])


def _segments_touch(a: _Exact, b: _Exact, c: _Exact, d: _Exact) -> bool:
    if (
        max(a[0], b[0]) < min(c[0], d[0])
        or max(c[0], d[0]) < min(a[0], b[0])
        or max(a[1], b[1]) < min(c[1], d[1])
        or max(c[1], d[1]) < min(a[1], b[1])
    ):
        return False
    o1, o2 = _orientation(a, b, c), _orientation(a, b, d)
    o3, o4 = _orientation(c, d, a), _orientation(c, d, b)
    if o1 != o2 and o3 != o4:
        return True
    return (
        (o1 == 0 and _on_segment(a, b, c))
        or (o2 == 0 and _on_segment(a, b, d))
        or (o3 == 0 and _on_segment(c, d, a))
        or (o4 == 0 and _on_segment(c, d, b))
    )


def _self_intersects(ring: Sequence[_Exact]) -> bool:
    count = len(ring)
    for i in range(count):
        a, b = ring[i], ring[(i + 1) % count]
        # Neighbouring edges share a vertex; they only collide by folding back.
        c = ring[(i + 2) % count]
        if _orientation(a, b, c) == 0 and (
            (a[0] - b[0]) * (c[0] - b[0]) + (a[1] - b[1]) * (c[1] - b[1]) > 0
        ):
            return True
        for j in range(i + 2, count):
            if i == 0 and j == count - 1:
                continue
            if _segments_touch(a, b, ring[j], ring[(j + 1) % count]):
                return True
    return False


def _clip_to_rectangle(
    ring: Sequence[_Exact], rectangle: tuple[Fraction, Fraction, Fraction, Fraction]
) -> list[_Exact]:
    """Sutherland-Hodgman against an axis-aligned box; the area is what matters."""
    min_x, min_y, max_x, max_y = rectangle
    edges = (
        (0, min_x, 1),
        (0, max_x, -1),
        (1, min_y, 1),
        (1, max_y, -1),
    )
    clipped = list(ring)
    for axis, limit, direction in edges:
        source, clipped = clipped, []
        for index, current in enumerate(source):
            previous = source[index - 1]
            current_in = (current[axis] - limit) * direction >= 0
            previous_in = (previous[axis] - limit) * direction >= 0
            if current_in != previous_in:
                t = (limit - previous[axis]) / (current[axis] - previous[axis])
                clipped.append(
                    (
                        previous[0] + t * (current[0] - previous[0]),
                        previous[1] + t * (current[1] - previous[1]),
                    )
                )
            if current_in:
                clipped.append(current)
        if not clipped:
            break
    return clipped
