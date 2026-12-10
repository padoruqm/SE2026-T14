from __future__ import annotations

import math
from functools import lru_cache

from pyproj import Geod, Transformer
from pyproj.exceptions import CRSError, ProjError

from app.core.errors import InvalidPointCloudError
from app.services.las_metadata import LasBounds

Point = tuple[float, float]

# A pair of tiles is reported as overlapping above this share of the smaller
# tile's area. Neighbouring tiles of one survey only touch along an edge.
MIN_OVERLAP_FRACTION = 0.01
# Shares below this are clipping noise (reprojected shared edges can differ in
# the last bits) and count as exactly 0.
NOISE_FRACTION = 1e-6

_GEOD = Geod(ellps="WGS84")


@lru_cache(maxsize=32)
def _to_wgs84(crs: str) -> Transformer:
    return Transformer.from_crs(crs, "EPSG:4326", always_xy=True)


def footprint_wgs84(bounds: LasBounds, crs: str) -> list[list[float]]:
    """The tile outline in WGS84 as a closed ring of [lon, lat]: the four
    corners of the XY bounds, south-west first, counter-clockwise in the tile CRS."""
    message = f"The coordinate system {crs} of the file cannot be converted to WGS84"
    try:
        transformer = _to_wgs84(crs)
        corners = [
            (bounds.minX, bounds.minY),
            (bounds.maxX, bounds.minY),
            (bounds.maxX, bounds.maxY),
            (bounds.minX, bounds.maxY),
        ]
        ring = [list(transformer.transform(x, y)) for x, y in corners]
    except (CRSError, ProjError) as exc:
        raise InvalidPointCloudError(message) from exc
    if not all(math.isfinite(value) for point in ring for value in point):
        raise InvalidPointCloudError(message)
    return [*ring, ring[0]]


def _area(polygon: list[Point]) -> float:
    """Signed shoelace area: positive for counter-clockwise."""
    return (
        sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1])) / 2
    )


def _counter_clockwise(ring: list[list[float]]) -> list[Point]:
    points = [(float(x), float(y)) for x, y in ring[:-1]]
    return points if _area(points) >= 0 else points[::-1]


def _clip(subject: list[Point], clip: list[Point]) -> list[Point]:
    """Sutherland-Hodgman: `subject` cut by every edge of the convex,
    counter-clockwise polygon `clip`."""
    result = subject
    for (ax, ay), (bx, by) in zip(clip, clip[1:] + clip[:1]):
        if not result:
            break

        def side(point: Point, ax=ax, ay=ay, bx=bx, by=by) -> float:
            return (bx - ax) * (point[1] - ay) - (by - ay) * (point[0] - ax)

        clipped: list[Point] = []
        for current, following in zip(result, result[1:] + result[:1]):
            side_current, side_following = side(current), side(following)
            if side_current >= 0:
                clipped.append(current)
            if (side_current >= 0) != (side_following >= 0):
                t = side_current / (side_current - side_following)
                clipped.append(
                    (
                        current[0] + t * (following[0] - current[0]),
                        current[1] + t * (following[1] - current[1]),
                    )
                )
        result = clipped
    return result


def overlap_fraction(first: list[list[float]], second: list[list[float]]) -> float:
    """Shared area of two convex footprints as a share of the smaller one (0 to 1).

    The intersection is exact (Sutherland-Hodgman) in lon/lat degrees. Both
    outlines are scaled the same way, so the share matches the one on the
    ground to well under 0.1% for tiles a few kilometres wide.
    """
    a, b = _counter_clockwise(first), _counter_clockwise(second)
    smaller = min(_area(a), _area(b))
    if smaller <= 0:
        return 0.0
    fraction = min(1.0, max(0.0, _area(_clip(a, b))) / smaller)
    return 0.0 if fraction < NOISE_FRACTION else fraction


def footprints_overlap(first: list[list[float]], second: list[list[float]]) -> bool:
    return overlap_fraction(first, second) > MIN_OVERLAP_FRACTION


def ring_area_km2(ring: list[list[float]]) -> float:
    """Geodesic area of a closed [lon, lat] ring on the WGS84 ellipsoid."""
    area, _ = _GEOD.polygon_area_perimeter([p[0] for p in ring], [p[1] for p in ring])
    return abs(area) / 1e6


def ring_bounds(ring: list[list[float]]) -> list[float]:
    """[west, south, east, north] of a ring."""
    lons, lats = [p[0] for p in ring], [p[1] for p in ring]
    return [min(lons), min(lats), max(lons), max(lats)]
