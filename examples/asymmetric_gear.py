"""Parametric asymmetric spur gear (P0 CAD benchmark with keyway, index hole, and optional missing tooth).

Usage:
  python scripts/u1 compile examples/asymmetric_gear.py --timeout 360 -o out.stl
  python examples/asymmetric_gear.py out.stl --missing-tooth 0
"""
from __future__ import annotations

import math
import sys

from build123d import Align, Box, Cylinder, Face, Pos, Solid, Wire, export_stl

NUM_TEETH = 16
OUTER_RADIUS_MM = 30.0
ROOT_RADIUS_MM = 24.0
THICKNESS_MM = 12.0
BORE_RADIUS_MM = 8.0
KEYWAY_WIDTH_MM = 5.0
KEYWAY_DEPTH_MM = 2.5
INDEX_HOLE_XY = (15.5, 6.0)
INDEX_HOLE_RADIUS_MM = 2.5


def build_gear(missing_tooth: int | None = None):
    pts: list[tuple[float, float]] = []
    step = 2.0 * math.pi / NUM_TEETH
    for i in range(NUM_TEETH):
        a0 = i * step
        a1 = a0 + 0.18 * step
        a2 = a0 + 0.30 * step
        a3 = a0 + 0.56 * step
        a4 = a0 + 0.68 * step
        r_tip = ROOT_RADIUS_MM if (missing_tooth is not None and i == missing_tooth) else OUTER_RADIUS_MM
        for ang, rad in [(a0, ROOT_RADIUS_MM), (a1, ROOT_RADIUS_MM), (a2, r_tip), (a3, r_tip), (a4, ROOT_RADIUS_MM)]:
            pts.append((rad * math.cos(ang), rad * math.sin(ang)))

    wire = Wire.make_polygon([*pts, pts[0]])
    gear = Solid.extrude(Face(wire), (0.0, 0.0, THICKNESS_MM))
    bore = Pos(0.0, 0.0, THICKNESS_MM / 2.0) * Cylinder(
        BORE_RADIUS_MM, THICKNESS_MM + 4.0, align=(Align.CENTER, Align.CENTER, Align.CENTER)
    )
    keyway = Pos((BORE_RADIUS_MM + KEYWAY_DEPTH_MM) / 2.0, 0.0, THICKNESS_MM / 2.0) * Box(
        BORE_RADIUS_MM + KEYWAY_DEPTH_MM, KEYWAY_WIDTH_MM, THICKNESS_MM + 4.0
    )
    index_hole = Pos(INDEX_HOLE_XY[0], INDEX_HOLE_XY[1], THICKNESS_MM / 2.0) * Cylinder(
        INDEX_HOLE_RADIUS_MM, THICKNESS_MM + 4.0, align=(Align.CENTER, Align.CENTER, Align.CENTER)
    )
    return gear - bore - keyway - index_hole


if __name__ == "__main__":
    out_path = sys.argv[1]
    missing = None
    if "--missing-tooth" in sys.argv:
        idx = sys.argv.index("--missing-tooth")
        missing = int(sys.argv[idx + 1])
    export_stl(build_gear(missing_tooth=missing), out_path, tolerance=0.02, angular_tolerance=0.08)
