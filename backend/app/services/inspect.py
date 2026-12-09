from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any

from app.core.errors import InvalidPointCloudError
from app.services.las_metadata import (
    HEADER_PROBE_BYTES,
    LasMetadata,
    parse_las_metadata,
    required_head_length,
)
from app.services.tile_layers import (
    SurveyTile,
    build_survey_layers,
    geometry_for_bounds,
    overlap_fraction,
)

ALLOWED_SUFFIXES = frozenset({".las", ".laz"})
MAX_INSPECT_HEAD_BYTES = 1024 * 1024


@dataclass(frozen=True, slots=True)
class InspectInput:
    name: str
    size: int
    head: str


@dataclass(frozen=True, slots=True)
class InspectedTile:
    source: InspectInput
    metadata: LasMetadata
    tile: SurveyTile


def inspect_files(files: list[InspectInput], max_upload_bytes: int) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    inspected: list[InspectedTile] = []

    for index, file in enumerate(files):
        result = _inspect_file(index, file, max_upload_bytes)
        if isinstance(result, InspectedTile):
            inspected.append(result)
            results.append(_ok_result(result, index))
        else:
            results.append(result)

    layers = build_survey_layers([item.tile for item in inspected])
    by_id = {tile.tile.id: tile for tile in inspected}
    layer_by_tile = {tile.id: layer for layer in layers for tile in layer.tiles}
    geometry_by_id = {
        item.tile.id: geometry_for_bounds(item.tile.bounds, item.tile.crs) for item in inspected
    }

    for index, result in enumerate(results):
        if result["status"] != "ok":
            continue
        tile_id = f"inspect-{index}"
        layer = layer_by_tile[tile_id]
        result["layerId"] = layer.id
        result["layerLabel"] = layer.label
        result["overlaps"] = [
            {"index": by_id[other.tile.id].tile.index, "fraction": fraction}
            for other in inspected
            if other.tile.id != tile_id
            if (
                fraction := overlap_fraction(geometry_by_id[tile_id], geometry_by_id[other.tile.id])
            )
            > 1e-8
        ]
        result["overlaps"].sort(key=lambda entry: (-entry["fraction"], entry["index"]))

    return {
        "files": results,
        "layers": [
            {
                "id": layer.id,
                "label": layer.label,
                "crs": layer.crs,
                "fileIndexes": list(layer.file_indexes),
                "pointCount": layer.point_count,
                "areaKm2": layer.area_km2,
                "isDefault": layer.is_default,
            }
            for layer in layers
        ],
    }


def _inspect_file(
    index: int, file: InspectInput, max_upload_bytes: int
) -> InspectedTile | dict[str, Any]:
    name = PurePosixPath(PureWindowsPath(file.name).name).name
    base = {
        "index": index,
        "name": name,
        "sizeBytes": file.size,
        "status": "invalid",
        "error": None,
        "pointCount": None,
        "crs": None,
        "footprint": None,
        "layerId": None,
        "layerLabel": None,
        "overlaps": [],
    }
    if PurePosixPath(name).suffix.lower() not in ALLOWED_SUFFIXES:
        base.update(status="unsupported", error="Only LAS and LAZ files are supported.")
        return base
    if file.size > max_upload_bytes:
        base.update(status="unsupported", error="The file exceeds the configured upload limit.")
        return base
    try:
        head = base64.b64decode(file.head, validate=True)
    except (binascii.Error, ValueError):
        base.update(error="The file header is not valid base64.")
        return base
    if len(head) > MAX_INSPECT_HEAD_BYTES:
        base.update(error="The file header is too large to inspect.")
        return base
    if len(head) < HEADER_PROBE_BYTES:
        base.update(status="incomplete", error="The file header is incomplete.")
        return base

    try:
        needed = required_head_length(head)
        if len(head) < needed:
            base.update(status="incomplete", error="The file header or CRS records are incomplete.")
            return base
        metadata = parse_las_metadata(head[:needed])
    except InvalidPointCloudError:
        base.update(error="The LAS/LAZ header is invalid.")
        return base

    base["pointCount"] = metadata.point_count
    base["crs"] = metadata.crs
    if metadata.crs is None:
        base.update(status="no_crs", error="The file does not declare a CRS.")
        return base

    try:
        geometry_for_bounds(metadata.bounds, metadata.crs)
    except ValueError:
        base.update(error="The file CRS or bounds could not be transformed.")
        return base

    tile = SurveyTile(
        id=f"inspect-{index}",
        name=name,
        crs=metadata.crs,
        point_count=metadata.point_count,
        size_bytes=file.size,
        bounds=metadata.bounds,
        year=metadata.year,
        index=index,
    )
    return InspectedTile(source=file, metadata=metadata, tile=tile)


def _ok_result(item: InspectedTile, index: int) -> dict[str, Any]:
    geometry = geometry_for_bounds(item.metadata.bounds, item.metadata.crs or "")
    return {
        "index": index,
        "name": PurePosixPath(PureWindowsPath(item.source.name).name).name,
        "sizeBytes": item.source.size,
        "status": "ok",
        "error": None,
        "pointCount": item.metadata.point_count,
        "crs": item.metadata.crs,
        "footprint": [list(point) for point in geometry.wgs84],
        "layerId": None,
        "layerLabel": None,
        "overlaps": [],
    }
