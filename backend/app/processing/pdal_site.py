from __future__ import annotations

import json
import math
import os
import struct
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from app.core.errors import InvalidPointCloudError
from app.processing.errors import (
    ProcessingInputError,
    ProcessorExecutionError,
    ProcessorTimeoutError,
    ProcessorUnavailableError,
)
from app.processing.pdal_crop import _read_metadata, _tail, _wkt
from app.services.las_metadata import (
    HEADER_PROBE_BYTES,
    LasMetadata,
    parse_las_scale,
)
from app.services.recipe import box_polygon

Stage = dict[str, Any]


def polygon_wkt(polygon: Sequence[Sequence[float]]) -> str:
    vertices = [(float(x), float(y)) for x, y in polygon]
    if vertices[0] != vertices[-1]:
        vertices.append(vertices[0])
    return "POLYGON((" + ", ".join(f"{_wkt(x)} {_wkt(y)}" for x, y in vertices) + "))"


def read_scale(path: Path) -> tuple[float, float, float]:
    with path.open("rb") as source:
        return parse_las_scale(source.read(HEADER_PROBE_BYTES + 100))


def finest_scale(paths: Sequence[Path]) -> tuple[float, float, float]:
    """The smallest scale per axis among the files' headers."""
    scales = [read_scale(path) for path in paths]
    return (
        min(s[0] for s in scales),
        min(s[1] for s in scales),
        min(s[2] for s in scales),
    )


def writer_stage(output: Path, scale: Sequence[float], inputs: list[str]) -> Stage:
    """`writers.las` that forwards the header fields the inputs agree on, with
    an explicit scale and `offset: auto`. Merged tiles each have their own
    offset, so nothing would be forwarded and the offset would fall back to 0;
    with a fine scale the coordinates then overflow int32 ("Unable to convert
    scaled value ... to int32")."""
    stage: Stage = {
        "type": "writers.las",
        "inputs": inputs,
        "filename": str(output),
        "forward": "all",
        "scale_x": _wkt(scale[0]),
        "scale_y": _wkt(scale[1]),
        "scale_z": _wkt(scale[2]),
        "offset_x": "auto",
        "offset_y": "auto",
        "offset_z": "auto",
    }
    if output.suffix.lower() == ".laz":
        stage["compression"] = True
    return stage


def _z_limits(low: float, high: float, negate: bool = False) -> str:
    return f"Z{'!' if negate else ''}[{_wkt(low)}:{_wkt(high)}]"


def _polygon_stages(
    previous: str,
    tag: str,
    polygon: Sequence[Sequence[float]],
    mode: str,
    z_range: Mapping[str, float] | None,
) -> tuple[list[Stage], str]:
    """Stages for one polygon op. `inside` keeps the points inside the polygon
    (and within the z range); `outside` removes exactly those points."""
    wkt = polygon_wkt(polygon)
    if mode == "inside":
        stages: list[Stage] = [
            {"type": "filters.crop", "polygon": wkt, "inputs": [previous], "tag": tag}
        ]
        if z_range is not None:
            stages.append(
                {
                    "type": "filters.range",
                    "limits": _z_limits(z_range["minZ"], z_range["maxZ"]),
                    "inputs": [tag],
                    "tag": f"{tag}z",
                }
            )
            return stages, f"{tag}z"
        return stages, tag
    if z_range is None:
        return [
            {
                "type": "filters.crop",
                "polygon": wkt,
                "outside": True,
                "inputs": [previous],
                "tag": tag,
            }
        ], tag
    # Outside with a height range: keep everything outside the polygon, plus
    # the points inside it that are above or below the range.
    return [
        {
            "type": "filters.crop",
            "polygon": wkt,
            "outside": True,
            "inputs": [previous],
            "tag": f"{tag}a",
        },
        {"type": "filters.crop", "polygon": wkt, "inputs": [previous], "tag": f"{tag}b"},
        {
            "type": "filters.range",
            "limits": _z_limits(z_range["minZ"], z_range["maxZ"], negate=True),
            "inputs": [f"{tag}b"],
            "tag": f"{tag}c",
        },
        {"type": "filters.merge", "inputs": [f"{tag}a", f"{tag}c"], "tag": tag},
    ], tag


def op_stages(op: Mapping[str, Any], previous: str, tag: str) -> tuple[list[Stage], str]:
    """The stages of one recipe op reading from the stage tagged `previous`,
    and the tag of its last stage."""
    kind = op["type"]
    if kind == "classFilter":
        codes = sorted(set(op["keep"]))
        stages: list[Stage] = [
            {
                "type": "filters.range",
                # A comma between ranges of one dimension means OR.
                "limits": ",".join(f"Classification[{c}:{c}]" for c in codes),
                "inputs": [previous],
                "tag": tag,
            }
        ]
        if op["excludeOverlap"]:
            # LAS 1.2 class 12 is read as Classification 0 with Overlap 1; LAS
            # 1.4 sets Overlap from the classification flag.
            stages.append(
                {
                    "type": "filters.range",
                    "limits": "Overlap[0:0]",
                    "inputs": [tag],
                    "tag": f"{tag}o",
                }
            )
            return stages, f"{tag}o"
        return stages, tag
    if kind == "box":
        center, size = op["center"], op["size"]
        z_range = {"minZ": center[2] - size[2] / 2, "maxZ": center[2] + size[2] / 2}
        polygon = box_polygon(center, size, op["rotationZ"])
        return _polygon_stages(previous, tag, polygon, "inside", z_range)
    if kind == "polygon":
        return _polygon_stages(previous, tag, op["polygon"], op["mode"], op["zRange"])
    raise ProcessingInputError(f"Unknown recipe op {kind!r}")


def site_pipeline(
    inputs: Sequence[Path],
    polygon: Sequence[Sequence[float]],
    ops: Sequence[Mapping[str, Any]],
    output: Path,
    scale: Sequence[float],
) -> list[Stage]:
    """The PDAL pipeline of a site build, as a tagged DAG: every tile is read
    and cropped to the site polygon on its own (rN -> cN), the crops are
    merged, the recipe ops run in order, and one LAS/LAZ is written."""
    if not inputs:
        raise ProcessingInputError("A site build needs at least one tile")
    site_wkt = polygon_wkt(polygon)
    stages: list[Stage] = []
    for index, path in enumerate(inputs):
        stages.append({"type": "readers.las", "filename": str(path), "tag": f"r{index}"})
        stages.append(
            {
                "type": "filters.crop",
                "polygon": site_wkt,
                "inputs": [f"r{index}"],
                "tag": f"c{index}",
            }
        )
    stages.append(
        {
            "type": "filters.merge",
            "inputs": [f"c{index}" for index in range(len(inputs))],
            "tag": "merged",
        }
    )
    last = "merged"
    for index, op in enumerate(ops):
        more, last = op_stages(op, last, f"op{index}")
        stages.extend(more)
    stages.append(writer_stage(output, scale, [last]))
    return stages


class PdalSiteProcessor:
    """Runs the site build pipeline with the `pdal` executable."""

    key = "pdal-site"

    def __init__(self, executable: str | None = None, timeout_seconds: float = 600) -> None:
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be finite and positive")
        self._executable = executable or os.getenv("APP_PDAL_PATH", "pdal")
        self._timeout_seconds = timeout_seconds

    def build(
        self,
        inputs: Sequence[Path],
        polygon: Sequence[Sequence[float]],
        ops: Sequence[Mapping[str, Any]],
        output: Path,
    ) -> LasMetadata:
        """Write the site's points to `output` (.las or .laz) and return its header."""
        for path in inputs:
            if not path.is_file():
                raise ProcessingInputError(f"Tile file is missing: {path.name}")
        try:
            scale = finest_scale(inputs)
        except (InvalidPointCloudError, OSError) as exc:
            raise ProcessingInputError("A tile header could not be read") from exc
        return self._run(site_pipeline(inputs, polygon, ops, output, scale), output)

    def export(self, input_path: Path, output: Path) -> LasMetadata:
        """Write a standalone LAS/LAZ copy of a built site without changing its points."""
        if not input_path.is_file():
            raise ProcessingInputError(f"Site dataset is missing: {input_path.name}")
        try:
            scale = read_scale(input_path)
        except (InvalidPointCloudError, OSError) as exc:
            raise ProcessingInputError("The site dataset header could not be read") from exc
        pipeline = [
            {"type": "readers.las", "filename": str(input_path), "tag": "site"},
            writer_stage(output, scale, ["site"]),
        ]
        return self._run(pipeline, output)

    def _run(self, pipeline: list[Stage], output: Path) -> LasMetadata:
        if output.exists():
            raise ProcessingInputError("The output file must not already exist")
        output.parent.mkdir(parents=True, exist_ok=True)
        try:
            completed = subprocess.run(
                [self._executable, "pipeline", "--stdin"],
                input=json.dumps(pipeline),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self._timeout_seconds,
                check=False,
            )
        except FileNotFoundError as exc:
            raise ProcessorUnavailableError("PDAL executable was not found") from exc
        except subprocess.TimeoutExpired as exc:
            output.unlink(missing_ok=True)
            raise ProcessorTimeoutError("PDAL exceeded its time limit") from exc
        except OSError as exc:
            raise ProcessorExecutionError("PDAL could not be started") from exc

        log = _tail(completed.stdout)
        if completed.returncode != 0:
            output.unlink(missing_ok=True)
            raise ProcessorExecutionError(
                "PDAL exited unsuccessfully", return_code=completed.returncode, stderr=log
            )
        if output.is_symlink() or not output.is_file():
            raise ProcessorExecutionError("PDAL produced no point cloud", stderr=log)
        try:
            return _read_metadata(output)
        except (InvalidPointCloudError, OSError, struct.error) as exc:
            output.unlink(missing_ok=True)
            raise ProcessorExecutionError(
                "PDAL produced an unreadable point cloud", stderr=log
            ) from exc
