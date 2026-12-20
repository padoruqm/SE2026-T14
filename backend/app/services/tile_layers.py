"""Survey layers: which tiles of a project belong to one survey (epoch).

Pure functions, no I/O. A layer is a set of tiles that tile the ground without
significant overlap. The rule, applied to the tiles in upload order:

1. `survey_key`: the file name without extension, split on `_`, with the
   trailing run of all-digit tokens (tile codes) dropped.
2. Tiles with a different (CRS, key) never share a layer.
3. Inside one (CRS, key), a tile joins the first layer where it overlaps none
   of the members by more than `NEW_LAYER_OVERLAP` (share of the smaller
   tile); when there is none it starts a new layer.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

# A tile overlapping a member of its layer by more than this share of the
# smaller tile is a re-delivery or a duplicate, not a neighbour.
NEW_LAYER_OVERLAP = 0.20

# Relative difference below which two layer areas are a tie.
AREA_TIE = 1e-3

_EXTENSIONS = (".copc.laz", ".laz", ".las")


@dataclass(frozen=True, slots=True)
class LayerTile:
    id: str
    crs: str
    key: str


@dataclass(frozen=True, slots=True)
class Layer:
    id: str
    label: str
    key: str
    crs: str
    tile_ids: tuple[str, ...]


def survey_key(filename: str, crs: str, creation_year: int | None) -> str:
    """`Kiama201103-LID1-C3-AHD_3026160_56_0002_0002.laz` gives
    `Kiama201103-LID1-C3-AHD`; `CL2_BA30_2024_1000_2837.copc.laz` gives
    `CL2_BA30`. A name made only of tile codes falls back to the CRS and the
    year of the LAS header."""
    stem = filename
    for extension in _EXTENSIONS:
        if stem.lower().endswith(extension):
            stem = stem[: -len(extension)]
            break
    tokens = stem.split("_")
    while tokens and tokens[-1].isdigit():
        tokens.pop()
    key = "_".join(tokens)
    if key:
        return key
    return f"{crs}-{creation_year if creation_year else 'unknown'}"


def derive_layers(
    tiles: Sequence[LayerTile], overlaps: Mapping[str, Mapping[str, float]]
) -> list[Layer]:
    """Group `tiles` (in upload order) into layers. `overlaps[a][b]` is the
    overlap share of tiles a and b; a missing pair is 0."""
    groups: list[tuple[LayerTile, list[str]]] = []
    for tile in tiles:
        for first, members in groups:
            if (first.crs, first.key) != (tile.crs, tile.key):
                continue
            if all(
                overlaps.get(tile.id, {}).get(member, 0.0) <= NEW_LAYER_OVERLAP
                for member in members
            ):
                members.append(tile.id)
                break
        else:
            groups.append((tile, [tile.id]))

    counts: dict[str, int] = {}
    layers: list[Layer] = []
    for first, members in groups:
        counts[first.key] = counts.get(first.key, 0) + 1
        number = counts[first.key]
        layers.append(
            Layer(
                id=f"layer_{first.id.removeprefix('tile_')}",
                label=first.key if number == 1 else f"{first.key} #{number}",
                key=first.key,
                crs=first.crs,
                tile_ids=tuple(members),
            )
        )
    return layers


def default_layer(
    layers: Sequence[Layer],
    area_km2: Mapping[str, float],
    point_count: Mapping[str, int],
) -> Layer | None:
    """The layer with the largest total footprint area. Areas within
    `AREA_TIE` of the largest count as equal (one 2 km tile and four 1 km tiles
    of the same square differ in the sixth digit); among those the most points
    wins, then the earliest layer."""
    if not layers:
        return None
    areas = [sum(area_km2[tile_id] for tile_id in layer.tile_ids) for layer in layers]
    points = [sum(point_count[tile_id] for tile_id in layer.tile_ids) for layer in layers]
    largest = max(areas)
    contenders = [index for index, area in enumerate(areas) if area >= largest * (1 - AREA_TIE)]
    return layers[max(contenders, key=lambda index: (points[index], -index))]
