from __future__ import annotations

import sqlite3
from typing import Any

from app.services.las_metadata import LasBounds
from app.services.tile_layers import (
    SurveyLayer,
    SurveyTile,
    build_survey_layers,
    geometry_for_bounds,
    overlap_fraction,
)


def load_project_tiles(connection: sqlite3.Connection, project_id: str) -> list[SurveyTile]:
    try:
        rows = connection.execute(
            "SELECT id, filename, size_bytes, point_count, crs, min_x, min_y, min_z, "
            "max_x, max_y, max_z, year FROM tiles WHERE project_id = ? "
            "ORDER BY created_at, filename COLLATE NOCASE, id",
            (project_id,),
        ).fetchall()
    except sqlite3.OperationalError as exc:
        if "no such table: tiles" not in str(exc):
            raise
        return []
    return [
        SurveyTile(
            id=row["id"],
            name=row["filename"],
            crs=row["crs"],
            point_count=row["point_count"],
            size_bytes=row["size_bytes"],
            year=row["year"],
            bounds=LasBounds(
                minX=row["min_x"],
                minY=row["min_y"],
                minZ=row["min_z"],
                maxX=row["max_x"],
                maxY=row["max_y"],
                maxZ=row["max_z"],
            ),
        )
        for row in rows
    ]


def project_layers(connection: sqlite3.Connection, project_id: str) -> list[SurveyLayer]:
    return build_survey_layers(load_project_tiles(connection, project_id))


def feature_collection(connection: sqlite3.Connection, project_id: str) -> dict[str, Any]:
    tiles = load_project_tiles(connection, project_id)
    layers = build_survey_layers(tiles)
    layer_by_tile = {tile.id: layer for layer in layers for tile in layer.tiles}
    default_layer = next((layer for layer in layers if layer.is_default), None)
    geometries = {tile.id: geometry_for_bounds(tile.bounds, tile.crs) for tile in tiles}
    features: list[dict[str, Any]] = []

    for tile in tiles:
        layer = layer_by_tile[tile.id]
        overlaps = [
            {
                "id": other.id,
                "fraction": fraction,
            }
            for other in tiles
            if other.id != tile.id
            if (fraction := overlap_fraction(geometries[tile.id], geometries[other.id])) > 1e-8
        ]
        overlaps.sort(key=lambda item: (-item["fraction"], item["id"]))
        features.append(
            {
                "type": "Feature",
                "geometry": _polygon(geometries[tile.id].wgs84),
                "properties": {
                    "kind": "tile",
                    "id": tile.id,
                    "name": tile.name,
                    "pointCount": tile.point_count,
                    "sizeBytes": tile.size_bytes,
                    "crs": tile.crs,
                    "crsMatchesProject": default_layer is None or tile.crs == default_layer.crs,
                    "layerId": layer.id,
                    "layerLabel": layer.label,
                    "inDefaultLayer": layer.is_default,
                    "overlaps": overlaps,
                },
            }
        )

    for layer in layers:
        features.append(
            {
                "type": "Feature",
                "geometry": _polygon(layer.footprint),
                "properties": {
                    "kind": "layer",
                    "id": layer.id,
                    "name": layer.label,
                    "tileCount": len(layer.tiles),
                    "pointCount": layer.point_count,
                    "crs": layer.crs,
                    "areaKm2": layer.area_km2,
                    "isDefault": layer.is_default,
                },
            }
        )
    return {"type": "FeatureCollection", "features": features}


def layer_summaries(layers: list[SurveyLayer]) -> list[dict[str, Any]]:
    return [
        {
            "id": layer.id,
            "label": layer.label,
            "crs": layer.crs,
            "tileCount": len(layer.tiles),
            "pointCount": layer.point_count,
            "areaKm2": layer.area_km2,
            "isDefault": layer.is_default,
        }
        for layer in layers
    ]


def _polygon(ring: tuple[tuple[float, float], ...]) -> dict[str, Any]:
    return {
        "type": "Polygon",
        "coordinates": [[list(point) for point in ring]],
    }
