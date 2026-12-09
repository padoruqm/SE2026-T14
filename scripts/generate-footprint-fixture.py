#!/usr/bin/env python3
"""Generate a small LAS file with known WGS84 bounds for footprint checks."""

from __future__ import annotations

import argparse
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "data" / "sample" / "footprint-demo.las"
HEADER_SIZE = 227
POINT_RECORD_SIZE = 20
SCALE = (0.0001, 0.0001, 0.01)
OFFSET = (174.0, -37.0, 0.0)
RAW_POINTS = ((0, 0, 0), (1_000, 1_000, 100))


def build_las() -> bytes:
    keys = struct.pack("<8H", 1, 1, 0, 1, 2048, 0, 1, 4326)
    vlr = struct.pack(
        "<H16sHH32s",
        0,
        b"LASF_Projection",
        34735,
        len(keys),
        b"Geographic coordinate system",
    )
    header = bytearray(HEADER_SIZE)
    header[:4] = b"LASF"
    header[24:26] = bytes((1, 2))
    struct.pack_into("<H", header, 92, 2024)
    struct.pack_into("<H", header, 94, HEADER_SIZE)
    struct.pack_into("<I", header, 96, HEADER_SIZE + len(vlr) + len(keys))
    struct.pack_into("<I", header, 100, 1)
    header[104] = 0
    struct.pack_into("<H", header, 105, POINT_RECORD_SIZE)
    struct.pack_into("<I", header, 107, len(RAW_POINTS))
    struct.pack_into("<I", header, 111, len(RAW_POINTS))
    struct.pack_into("<3d", header, 131, *SCALE)
    struct.pack_into("<3d", header, 155, *OFFSET)

    coordinates = [
        tuple(raw[axis] * SCALE[axis] + OFFSET[axis] for axis in range(3))
        for raw in RAW_POINTS
    ]
    xs, ys, zs = zip(*coordinates, strict=True)
    struct.pack_into(
        "<6d",
        header,
        179,
        max(xs),
        min(xs),
        max(ys),
        min(ys),
        max(zs),
        min(zs),
    )

    records = bytearray()
    for x, y, z in RAW_POINTS:
        record = bytearray(POINT_RECORD_SIZE)
        struct.pack_into("<3i", record, 0, x, y, z)
        records.extend(record)
    return bytes(header) + vlr + keys + records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    output = parser.parse_args().output
    output.parent.mkdir(parents=True, exist_ok=True)
    data = build_las()
    output.write_bytes(data)
    print(f"Created {output} ({len(data)} bytes, EPSG:4326)")


if __name__ == "__main__":
    main()
