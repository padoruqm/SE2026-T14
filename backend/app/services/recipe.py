from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from app.services.crop_polygon import MAX_POLYGON_VERTICES, CropPolygonError, validate_ring

MAX_OPS = 50
MAX_CLASS_CODE = 255

Location = list[str]


class RecipeError(ValueError):
    """A recipe that does not follow SPEC section 5. `location` is the path of
    the offending value inside the recipe, for example ["ops", "2", "keep"]."""

    def __init__(self, location: Location, message: str) -> None:
        super().__init__(message)
        self.location = location


def empty_recipe() -> dict[str, Any]:
    return {"version": 1, "ops": []}


def _keys(value: object, required: set[str], where: Location) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise RecipeError(where, "Must be an object")
    missing = sorted(required - set(value))
    if missing:
        raise RecipeError([*where, missing[0]], "Field required")
    unknown = sorted(set(value) - required)
    if unknown:
        raise RecipeError([*where, unknown[0]], "Unknown field")
    return value


def _number(value: object, where: Location) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RecipeError(where, "Must be a number")
    try:
        number = float(value)
    except OverflowError as exc:
        raise RecipeError(where, "Must be a finite number") from exc
    if not math.isfinite(number):
        raise RecipeError(where, "Must be a finite number")
    return number


def _triple(value: object, where: Location) -> list[float]:
    if not isinstance(value, list) or len(value) != 3:
        raise RecipeError(where, "Must be a list of 3 numbers")
    return [_number(item, [*where, str(i)]) for i, item in enumerate(value)]


def _class_filter(op: Mapping[str, Any], where: Location) -> dict[str, Any]:
    _keys(op, {"type", "keep", "excludeOverlap"}, where)
    keep = op["keep"]
    if not isinstance(keep, list) or not keep:
        raise RecipeError([*where, "keep"], "Must be a non-empty list of class codes")
    for i, code in enumerate(keep):
        if isinstance(code, bool) or not isinstance(code, int):
            raise RecipeError([*where, "keep", str(i)], "Must be an integer class code")
        if not 0 <= code <= MAX_CLASS_CODE:
            raise RecipeError([*where, "keep", str(i)], "Class codes are 0 to 255")
    if not isinstance(op["excludeOverlap"], bool):
        raise RecipeError([*where, "excludeOverlap"], "Must be true or false")
    return {"type": "classFilter", "keep": list(keep), "excludeOverlap": op["excludeOverlap"]}


def _box(op: Mapping[str, Any], where: Location) -> dict[str, Any]:
    _keys(op, {"type", "center", "size", "rotationZ", "mode"}, where)
    center = _triple(op["center"], [*where, "center"])
    size = _triple(op["size"], [*where, "size"])
    for i, value in enumerate(size):
        if value <= 0:
            raise RecipeError([*where, "size", str(i)], "Must be greater than 0")
    rotation = _number(op["rotationZ"], [*where, "rotationZ"])
    if op["mode"] != "inside":
        raise RecipeError([*where, "mode"], "A box keeps what is inside: mode must be inside")
    return {"type": "box", "center": center, "size": size, "rotationZ": rotation, "mode": "inside"}


def _polygon(op: Mapping[str, Any], where: Location) -> dict[str, Any]:
    _keys(op, {"type", "mode", "polygon", "zRange"}, where)
    if op["mode"] not in ("inside", "outside"):
        raise RecipeError([*where, "mode"], "Must be inside or outside")
    raw = op["polygon"]
    if not isinstance(raw, list) or len(raw) > MAX_POLYGON_VERTICES + 1:
        raise RecipeError(
            [*where, "polygon"], f"Must be a list of at most {MAX_POLYGON_VERTICES} vertices"
        )
    vertices: list[list[float]] = []
    for i, vertex in enumerate(raw):
        if not isinstance(vertex, list) or len(vertex) != 2:
            raise RecipeError([*where, "polygon", str(i)], "Must be an [x, y] pair")
        vertices.append(
            [_number(v, [*where, "polygon", str(i), str(j)]) for j, v in enumerate(vertex)]
        )
    try:
        validate_ring(vertices)
    except CropPolygonError as exc:
        raise RecipeError([*where, "polygon"], str(exc)) from exc
    z_range = op["zRange"]
    if z_range is not None:
        _keys(z_range, {"minZ", "maxZ"}, [*where, "zRange"])
        low = _number(z_range["minZ"], [*where, "zRange", "minZ"])
        high = _number(z_range["maxZ"], [*where, "zRange", "maxZ"])
        if low > high:
            raise RecipeError([*where, "zRange"], "minZ must not be greater than maxZ")
        z_range = {"minZ": low, "maxZ": high}
    return {"type": "polygon", "mode": op["mode"], "polygon": vertices, "zRange": z_range}


_OPS = {"classFilter": _class_filter, "box": _box, "polygon": _polygon}


def validate_recipe(recipe: object) -> dict[str, Any]:
    """Check a recipe against SPEC section 5 and return it with numbers as floats.

    Every op must have exactly its documented keys; unknown keys, wrong types,
    non-finite numbers, a polygon that crosses itself or has no area, and more
    than MAX_OPS ops are refused with RecipeError."""
    value = _keys(recipe, {"version", "ops"}, [])
    if isinstance(value["version"], bool) or value["version"] != 1:
        raise RecipeError(["version"], "Must be 1")
    ops = value["ops"]
    if not isinstance(ops, list):
        raise RecipeError(["ops"], "Must be a list")
    if len(ops) > MAX_OPS:
        raise RecipeError(["ops"], f"A recipe may have at most {MAX_OPS} steps")
    validated: list[dict[str, Any]] = []
    for index, op in enumerate(ops):
        where = ["ops", str(index)]
        if not isinstance(op, Mapping):
            raise RecipeError(where, "Must be an object")
        kind = op.get("type")
        if not isinstance(kind, str) or kind not in _OPS:
            raise RecipeError([*where, "type"], "Must be classFilter, box or polygon")
        validated.append(_OPS[kind](op, where))
    return {"version": 1, "ops": validated}


def classes_kept(recipe: Mapping[str, Any]) -> list[int] | None:
    """The class codes a recipe can keep: the intersection of every classFilter
    `keep` list, sorted; None when the recipe has no class filter."""
    kept: set[int] | None = None
    for op in recipe.get("ops", []):
        if op.get("type") == "classFilter":
            codes = set(op["keep"])
            kept = codes if kept is None else kept & codes
    return None if kept is None else sorted(kept)


def box_polygon(
    center: Sequence[float], size: Sequence[float], rotation: float
) -> list[list[float]]:
    """The four XY corners of a box rotated by `rotation` radians counter-clockwise
    about its centre, counter-clockwise from the corner at (-x, -y)."""
    cx, cy = center[0], center[1]
    hx, hy = size[0] / 2, size[1] / 2
    cos, sin = math.cos(rotation), math.sin(rotation)
    return [
        [cx + dx * cos - dy * sin, cy + dx * sin + dy * cos]
        for dx, dy in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy))
    ]
