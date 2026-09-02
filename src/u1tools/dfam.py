from __future__ import annotations

import argparse
from pathlib import Path

from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root

# Numeric defaults mirrored from agent.md so the checker can run unattended.
NOMINAL_BED = (270.0, 270.0, 270.0)
SAFE_BED = (250.0, 250.0, 250.0)
OVERHANG_DEG = 45.0
MIN_WALL_MM = 0.8
NOZZLE_MM = 0.4


def validate_mesh(path: Path, *, safe_volume: bool = True) -> dict:
    try:
        import numpy as np
        import trimesh
    except ImportError as e:
        return {"ok": False, "tool": "u1-dfam", "error": f"missing dependency: {e}"}

    path = path.resolve()
    if not path.is_file():
        return {"ok": False, "tool": "u1-dfam", "error": f"mesh not found: {path}"}

    loaded = trimesh.load(path, force="mesh")
    if isinstance(loaded, trimesh.Scene):
        loaded = loaded.dump(concatenate=True)
    if not isinstance(loaded, trimesh.Trimesh):
        return {"ok": False, "tool": "u1-dfam", "error": "file did not load as a triangle mesh"}

    mesh: trimesh.Trimesh = loaded
    issues: list[dict] = []
    bbox = mesh.bounds
    size = (mesh.extents if mesh.extents is not None else np.zeros(3)).tolist()
    limit = SAFE_BED if safe_volume else NOMINAL_BED
    fits = all(size[i] <= limit[i] + 1e-6 for i in range(3))
    if not fits:
        issues.append(
            {
                "code": "bbox_exceeds_volume",
                "severity": "error",
                "detail": f"extents { [round(x, 3) for x in size] } mm exceed {list(limit)} mm",
            }
        )
    if size[0] > NOMINAL_BED[0] or size[1] > NOMINAL_BED[1] or size[2] > NOMINAL_BED[2]:
        issues.append(
            {
                "code": "bbox_exceeds_nominal_270",
                "severity": "error",
                "detail": "geometry does not fit the U1 270³ mm envelope",
            }
        )

    watertight = bool(mesh.is_watertight)
    winding = bool(getattr(mesh, "is_winding_consistent", True))
    volume = float(mesh.volume) if watertight else 0.0
    if not watertight:
        issues.append({"code": "not_watertight", "severity": "error", "detail": "mesh is not manifold/watertight"})
    if not winding:
        issues.append({"code": "bad_winding", "severity": "error", "detail": "inconsistent face winding / inverted normals"})
    if watertight and volume <= 0:
        issues.append({"code": "non_positive_volume", "severity": "error", "detail": f"volume={volume}"})

    # Overhangs: faces whose normal is more than OVERHANG_DEG past vertical, excluding the bed face.
    z_up = np.array([0.0, 0.0, 1.0])
    dots = mesh.face_normals.dot(z_up)
    dots = np.clip(dots, -1.0, 1.0)
    angle_from_up = np.degrees(np.arccos(dots))
    # 0° = facing up, 90° = vertical wall, 135° = 45° overhang, 180° = facing down.
    overhang_mask = angle_from_up > (90.0 + OVERHANG_DEG)
    zmin = float(mesh.bounds[0, 2])
    centroids = mesh.triangles_center
    on_bed = np.abs(centroids[:, 2] - zmin) < 0.2
    facing_down = dots < -0.95
    overhang_mask = overhang_mask & ~(on_bed & facing_down)
    overhang_area = float(mesh.area_faces[overhang_mask].sum()) if overhang_mask.any() else 0.0
    max_overhang = float(angle_from_up[overhang_mask].max()) if overhang_mask.any() else 0.0
    needs_supports = overhang_area > 1.0
    if needs_supports:
        issues.append(
            {
                "code": "overhangs",
                "severity": "warning",
                "detail": (
                    f"{overhang_area:.1f} mm² of faces steeper than {OVERHANG_DEG}° from vertical "
                    f"(max {max_overhang:.1f}° from +Z). Reorient, add chamfers, or plan supports "
                    "(optionally a different material on T3)."
                ),
            }
        )

    min_wall = None
    wall_at = None
    if watertight and mesh.faces.shape[0] > 0:
        min_wall, wall_at = _min_wall_mm(mesh)
        if min_wall is not None and min_wall < MIN_WALL_MM:
            issues.append(
                {
                    "code": "thin_wall",
                    "severity": "error",
                    "detail": (
                        f"min wall ≈ {min_wall:.2f} mm at {wall_at} "
                        f"(need ≥ {MIN_WALL_MM} mm for {NOZZLE_MM} mm nozzle / 2 perimeters)"
                    ),
                }
            )

    errors = [i for i in issues if i["severity"] == "error"]
    return {
        "ok": len(errors) == 0,
        "tool": "u1-dfam",
        "src": str(path),
        "units": "mm",
        "watertight": watertight,
        "winding_consistent": winding,
        "volume_mm3": round(volume, 3),
        "area_mm2": round(float(mesh.area), 3),
        "bbox_min_mm": [round(float(x), 3) for x in bbox[0]],
        "bbox_max_mm": [round(float(x), 3) for x in bbox[1]],
        "extents_mm": [round(float(x), 3) for x in size],
        "triangle_count": int(mesh.faces.shape[0]),
        "fits_safe_250": all(size[i] <= SAFE_BED[i] + 1e-6 for i in range(3)),
        "fits_nominal_270": all(size[i] <= NOMINAL_BED[i] + 1e-6 for i in range(3)),
        "overhang": {
            "threshold_deg": OVERHANG_DEG,
            "area_mm2": round(overhang_area, 2),
            "max_angle_from_up_deg": round(max_overhang, 2),
            "needs_supports": needs_supports,
        },
        "min_wall_mm": None if min_wall is None else round(min_wall, 3),
        "min_wall_at_mm": wall_at,
        "nozzle_mm": NOZZLE_MM,
        "issues": issues,
        "hint": (
            None
            if not issues
            else "Fix errors in CAD (outer loop). Warnings may be accepted if you declare supports/orientation."
        ),
    }


def _min_wall_mm(mesh, samples: int = 300) -> tuple[float | None, list[float] | None]:
    import numpy as np
    import trimesh

    try:
        points, face_idx = trimesh.sample.sample_surface(mesh, samples)
    except Exception:
        return None, None
    normals = mesh.face_normals[face_idx]
    origins = points - normals * 1e-3
    try:
        hits = mesh.ray.intersects_location(ray_origins=origins, ray_directions=-normals, multiple_hits=False)
    except Exception:
        return None, None
    locations, index_ray, _index_tri = hits
    if len(index_ray) == 0:
        return None, None
    dists = np.linalg.norm(locations - origins[index_ray], axis=1)
    mask = dists > 0.05
    if not np.any(mask):
        return None, None
    kept = dists[mask]
    i = int(np.argmin(kept))
    at = locations[mask][i]
    return float(kept.min()), [round(float(x), 3) for x in at]


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    p = argparse.ArgumentParser(prog="u1 dfam")
    p.add_argument("src", type=Path)
    p.add_argument("--allow-full-bed", action="store_true", help="use 270³ instead of the 250³ safety box")
    args = p.parse_args(argv)
    return emit(validate_mesh(args.src, safe_volume=not args.allow_full_bed))
