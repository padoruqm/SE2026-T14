from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from pyproj import CRS, Geod, Transformer
from pyproj.exceptions import CRSError, ProjError

from app.services.las_metadata import LasBounds

_EDGE_SEGMENTS = 16
_YEAR = re.compile(r"^(?:19|20)\d{2}$")
_NUMBER = re.compile(r"^\d+$")
_GEOD = Geod(ellps="WGS84")
_EQUAL_AREA = CRS.from_epsg(6933)


@dataclass(frozen=True, slots=True)
class SurveyTile:
    id: str
    name: str
    crs: str
    point_count: int
    size_bytes: int
    bounds: LasBounds
    year: int | None = None
    index: int | None = None


@dataclass(frozen=True, slots=True)
class TileGeometry:
    wgs84: tuple[tuple[float, float], ...]
    equal_area: tuple[tuple[float, float], ...]
    area_m2: float


@dataclass(frozen=True, slots=True)
class SurveyLayer:
    id: str
    label: str
    crs: str
    tiles: tuple[SurveyTile, ...]
    file_indexes: tuple[int, ...]
    point_count: int
    area_km2: float
    is_default: bool
    footprint: tuple[tuple[float, float], ...]


def geometry_for_bounds(bounds: LasBounds, crs: str) -> TileGeometry:
    try:
        source = CRS.from_user_input(crs)
        geographic = Transformer.from_crs(source, CRS.from_epsg(4326), always_xy=True)
        equal_area = Transformer.from_crs(source, _EQUAL_AREA, always_xy=True)
        source_ring = _bounds_ring(bounds)
        wgs_points = tuple(_transform_ring(geographic, source_ring))
        area_points = tuple(_transform_ring(equal_area, source_ring))
    except (CRSError, ProjError, ValueError, OverflowError) as exc:
        raise ValueError(f"Could not transform LAS bounds from {crs}") from exc

    if any(not (-180 <= x <= 180 and -90 <= y <= 90) for x, y in wgs_points):
        raise ValueError(f"LAS bounds transformed outside WGS84 from {crs}")
    area, _ = _GEOD.polygon_area_perimeter(
        [point[0] for point in wgs_points],
        [point[1] for point in wgs_points],
    )
    area = abs(area)
    if not math.isfinite(area) or area <= 0:
        raise ValueError("LAS bounds do not enclose a measurable area")
    return TileGeometry(wgs_points, area_points, area)


def overlap_fraction(first: TileGeometry, second: TileGeometry) -> float:
    first_x = [point[0] for point in first.equal_area]
    first_y = [point[1] for point in first.equal_area]
    second_x = [point[0] for point in second.equal_area]
    second_y = [point[1] for point in second.equal_area]
    if (
        max(first_x) <= min(second_x)
        or max(second_x) <= min(first_x)
        or max(first_y) <= min(second_y)
        or max(second_y) <= min(first_y)
    ):
        return 0.0
    first_area = abs(_signed_area(first.equal_area))
    second_area = abs(_signed_area(second.equal_area))
    smaller = min(first_area, second_area)
    if smaller <= 0:
        return 0.0
    intersection = _clip_convex(first.equal_area, second.equal_area)
    if len(intersection) < 4:
        return 0.0
    shared = abs(_signed_area(intersection))
    return min(1.0, max(0.0, shared / smaller))


def build_survey_layers(tiles: Sequence[SurveyTile]) -> list[SurveyLayer]:
    """Group by survey name and CRS, splitting overlapping tiles; prefer newer surveys."""
    if not tiles:
        return []

    geometries = {tile.id: geometry_for_bounds(tile.bounds, tile.crs) for tile in tiles}
    grouped: dict[tuple[str, str], list[list[SurveyTile]]] = {}
    labels: dict[tuple[str, str], str] = {}

    for tile in tiles:
        label = survey_label(tile.name)
        key = (label.casefold(), tile.crs)
        labels[key] = label
        candidates = grouped.setdefault(key, [])
        layer = next(
            (
                group
                for group in candidates
                if all(
                    overlap_fraction(geometries[tile.id], geometries[member.id]) <= 1e-8
                    for member in group
                )
            ),
            None,
        )
        if layer is None:
            layer = []
            candidates.append(layer)
        layer.append(tile)

    layers: list[SurveyLayer] = []
    used_ids: set[str] = set()
    for key, groups in grouped.items():
        label = labels[key]
        slug = _slug(label) or "survey"
        for number, group in enumerate(groups, start=1):
            base_id = f"layer_{slug}"
            candidate_id = base_id if number == 1 else f"{base_id}_{number}"
            if candidate_id in used_ids:
                crs_slug = _slug(key[1]) or "crs"
                candidate_id = f"{base_id}_{crs_slug}"
            suffix = 2
            unique_id = candidate_id
            while unique_id in used_ids:
                unique_id = f"{candidate_id}_{suffix}"
                suffix += 1
            used_ids.add(unique_id)
            rings = [geometries[tile.id].wgs84 for tile in group]
            points = [point for ring in rings for point in ring[:-1]]
            min_x = min(point[0] for point in points)
            max_x = max(point[0] for point in points)
            min_y = min(point[1] for point in points)
            max_y = max(point[1] for point in points)
            footprint = (
                (min_x, min_y),
                (max_x, min_y),
                (max_x, max_y),
                (min_x, max_y),
                (min_x, min_y),
            )
            layers.append(
                SurveyLayer(
                    id=unique_id,
                    label=label,
                    crs=key[1],
                    tiles=tuple(group),
                    file_indexes=tuple(tile.index for tile in group if tile.index is not None),
                    point_count=sum(tile.point_count for tile in group),
                    area_km2=sum(geometries[tile.id].area_m2 for tile in group) / 1_000_000,
                    is_default=False,
                    footprint=footprint,
                )
            )

    default_index = max(
        range(len(layers)),
        key=lambda index: (
            max((tile.year or 0 for tile in layers[index].tiles), default=0),
            layers[index].point_count,
            layers[index].label.casefold(),
        ),
    )
    return [
        SurveyLayer(
            id=layer.id,
            label=layer.label,
            crs=layer.crs,
            tiles=layer.tiles,
            file_indexes=layer.file_indexes,
            point_count=layer.point_count,
            area_km2=layer.area_km2,
            is_default=index == default_index,
            footprint=layer.footprint,
        )
        for index, layer in enumerate(layers)
    ]


def survey_label(filename: str) -> str:
    stem = filename
    for suffix in (".copc.laz", ".laz", ".las"):
        if stem.lower().endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    parts = [part for part in re.split(r"[_\-\s]+", stem.strip()) if part]
    parts = [part for part in parts if not _YEAR.fullmatch(part)]
    if len(parts) >= 2 and _NUMBER.fullmatch(parts[-1]) and _NUMBER.fullmatch(parts[-2]):
        parts = parts[:-2]
    elif len(parts) > 1 and _NUMBER.fullmatch(parts[-1]):
        parts = parts[:-1]
    return "_".join(parts) or stem or filename


def _bounds_ring(bounds: LasBounds) -> tuple[tuple[float, float], ...]:
    corners = (
        (bounds.minX, bounds.minY),
        (bounds.maxX, bounds.minY),
        (bounds.maxX, bounds.maxY),
        (bounds.minX, bounds.maxY),
        (bounds.minX, bounds.minY),
    )
    points: list[tuple[float, float]] = []
    for start, end in zip(corners, corners[1:]):
        for step in range(_EDGE_SEGMENTS):
            fraction = step / _EDGE_SEGMENTS
            points.append(
                (
                    start[0] + (end[0] - start[0]) * fraction,
                    start[1] + (end[1] - start[1]) * fraction,
                )
            )
    points.append(corners[-1])
    return tuple(points)


def _transform_ring(
    transformer: Transformer, ring: Sequence[tuple[float, float]]
) -> list[tuple[float, float]]:
    result: list[tuple[float, float]] = []
    for x, y in ring:
        tx, ty = transformer.transform(x, y, errcheck=True)
        if not math.isfinite(tx) or not math.isfinite(ty):
            raise ValueError("LAS bounds could not be transformed")
        result.append((tx, ty))
    return result


def _signed_area(ring: Sequence[tuple[float, float]]) -> float:
    return sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:], strict=False)) / 2


def _clip_convex(
    subject: Sequence[tuple[float, float]], clipper: Sequence[tuple[float, float]]
) -> list[tuple[float, float]]:
    output = list(subject[:-1])
    boundary = list(clipper[:-1])
    if _signed_area(boundary + boundary[:1]) < 0:
        boundary.reverse()

    for start, end in zip(boundary, boundary[1:] + boundary[:1], strict=True):
        if not output:
            break
        incoming, output = output, []
        previous = incoming[-1]
        for current in incoming:
            current_inside = _cross(start, end, current) >= -1e-7
            previous_inside = _cross(start, end, previous) >= -1e-7
            if current_inside:
                if not previous_inside:
                    output.append(_line_intersection(previous, current, start, end))
                output.append(current)
            elif previous_inside:
                output.append(_line_intersection(previous, current, start, end))
            previous = current

    if len(output) < 3:
        return []
    return [*output, output[0]]


def _cross(
    start: tuple[float, float],
    end: tuple[float, float],
    point: tuple[float, float],
) -> float:
    return (end[0] - start[0]) * (point[1] - start[1]) - (end[1] - start[1]) * (point[0] - start[0])


def _line_intersection(
    first: tuple[float, float],
    second: tuple[float, float],
    start: tuple[float, float],
    end: tuple[float, float],
) -> tuple[float, float]:
    dx1, dy1 = second[0] - first[0], second[1] - first[1]
    dx2, dy2 = end[0] - start[0], end[1] - start[1]
    denominator = dx1 * dy2 - dy1 * dx2
    if abs(denominator) < 1e-12:
        return second
    amount = ((start[0] - first[0]) * dy2 - (start[1] - first[1]) * dx2) / denominator
    return first[0] + amount * dx1, first[1] + amount * dy1


def _slug(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", normalized.lower()).strip("_")
