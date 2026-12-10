from __future__ import annotations

from dataclasses import dataclass, field

from app.core.errors import InvalidPointCloudError
from app.services.footprints import (
    MIN_OVERLAP_FRACTION,
    footprint_wgs84,
    overlap_fraction,
    ring_area_km2,
)
from app.services.las_metadata import (
    HEADER_PROBE_BYTES,
    LasBounds,
    parse_las_metadata,
    required_head_length,
)
from app.services.tile_layers import LayerTile, default_layer, derive_layers, survey_key

_EXTENSIONS = (".copc.laz", ".laz", ".las")


@dataclass(slots=True)
class InspectedFile:
    index: int
    name: str
    size_bytes: int | None
    status: str  # ok | invalid | no_crs | unsupported | incomplete
    error: str | None = None
    point_count: int | None = None
    crs: str | None = None
    bounds: LasBounds | None = None
    footprint: list[list[float]] | None = None
    layer_id: str | None = None
    layer_label: str | None = None
    overlaps: list[tuple[int, float]] = field(default_factory=list)
    key: str | None = None


@dataclass(frozen=True, slots=True)
class InspectedLayer:
    id: str
    label: str
    crs: str
    file_indexes: list[int]
    point_count: int
    area_km2: float
    is_default: bool


def _inspect_one(index: int, name: str, size: int | None, head: bytes) -> InspectedFile:
    result = InspectedFile(index=index, name=name, size_bytes=size, status="ok")
    if not name.lower().endswith(_EXTENSIONS):
        result.status, result.error = "unsupported", "Not a .las, .laz or .copc.laz file"
        return result
    try:
        if len(head) < HEADER_PROBE_BYTES:
            raise InvalidPointCloudError()
        needed = required_head_length(head)
        if len(head) < needed:
            result.status = "incomplete"
            result.error = f"The header needs {needed} bytes, {len(head)} were sent"
            return result
        metadata = parse_las_metadata(head[:needed])
    except InvalidPointCloudError:
        result.status, result.error = "invalid", "Not a readable LAS/LAZ header"
        return result
    result.point_count = metadata.point_count
    result.bounds = metadata.bounds
    if metadata.crs is None:
        result.status, result.error = "no_crs", "The file declares no coordinate system"
        return result
    result.crs = metadata.crs
    result.footprint = footprint_wgs84(metadata.bounds, metadata.crs)
    result.key = survey_key(name, metadata.crs, metadata.creation_year)
    return result


def inspect_headers(
    items: list[tuple[str, int | None, bytes]],
) -> tuple[list[InspectedFile], list[InspectedLayer]]:
    """Read the LAS headers of local files (sent without their points) and group
    them the way an upload would: footprints in WGS84, exact overlaps, survey
    layers and the default layer. Nothing is stored."""
    files = [_inspect_one(i, name, size, head) for i, (name, size, head) in enumerate(items)]
    valid = [f for f in files if f.status == "ok"]

    overlaps: dict[str, dict[str, float]] = {}
    for a_pos, a in enumerate(valid):
        for b in valid[a_pos + 1 :]:
            fraction = overlap_fraction(a.footprint, b.footprint)  # type: ignore[arg-type]
            if fraction > MIN_OVERLAP_FRACTION:
                fraction = round(fraction, 6)
                a.overlaps.append((b.index, fraction))
                b.overlaps.append((a.index, fraction))
                overlaps.setdefault(f"f{a.index}", {})[f"f{b.index}"] = fraction
                overlaps.setdefault(f"f{b.index}", {})[f"f{a.index}"] = fraction

    layer_tiles = [LayerTile(id=f"f{f.index}", crs=f.crs, key=f.key) for f in valid]  # type: ignore[arg-type]
    layers = derive_layers(layer_tiles, overlaps)
    by_id = {f"f{f.index}": f for f in valid}
    tile_area = {tid: ring_area_km2(f.footprint) for tid, f in by_id.items()}  # type: ignore[arg-type]
    tile_points = {tid: f.point_count or 0 for tid, f in by_id.items()}
    area: dict[str, float] = {}
    points: dict[str, int] = {}
    for layer in layers:
        area[layer.id] = sum(tile_area[t] for t in layer.tile_ids)
        points[layer.id] = sum(tile_points[t] for t in layer.tile_ids)
        for tile_id in layer.tile_ids:
            by_id[tile_id].layer_id = f"pending_{layer.id.removeprefix('layer_')}"
            by_id[tile_id].layer_label = layer.label
    chosen = default_layer(layers, tile_area, tile_points)
    inspected = [
        InspectedLayer(
            id=f"pending_{layer.id.removeprefix('layer_')}",
            label=layer.label,
            crs=layer.crs,
            file_indexes=[by_id[t].index for t in layer.tile_ids],
            point_count=points[layer.id],
            area_km2=round(area[layer.id], 6),
            is_default=chosen is not None and chosen.id == layer.id,
        )
        for layer in layers
    ]
    return files, inspected
