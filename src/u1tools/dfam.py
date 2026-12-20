from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root
from u1tools.profile import PrinterProfile, load_profile, parse_vec3

# Legacy constants retained for backward compatibility with external imports.
NOMINAL_BED = (270.0, 270.0, 270.0)
SAFE_BED = (250.0, 250.0, 250.0)
OVERHANG_DEG = 45.0
MIN_WALL_MM = 0.8
NOZZLE_MM = 0.4


@dataclass
class _Body:
    mesh: Any
    name: str
    color: str = "#8AB5C1"
    tool: str | None = None


def _load_bodies(path: Path) -> list[_Body]:
    """Keep the original coordinates and part order for DfAM and preview."""
    from u1tools.mesh import load_mesh

    if path.suffix.lower() != ".json":
        return [_Body(load_mesh(path), path.stem)]
    spec = json.loads(path.read_text(encoding="utf-8-sig"))
    items = spec.get("objects") or spec.get("parts")
    if not isinstance(items, list) or not items:
        raise ValueError("toolmap must contain a non-empty objects[]")
    result = []
    for item in items:
        src = path.parent / (item.get("path") or item["src"])
        result.append(_Body(
            load_mesh(src), str(item.get("name") or src.stem),
            str(item.get("color") or "#CCCCCC"), str(item.get("tool") or "").upper() or None,
        ))
    return result


def _decorative_strategy(nozzle: float, wall: float, supports: bool, tools: int) -> dict[str, Any]:
    """Slicer comparison candidates only. Never change a process profile or geometry."""
    layer = round(nozzle * 0.3, 3)
    return {
        "scope": "Non-load-bearing art only. Trial settings, subject to the printer and material preset.",
        "detail_layer_mm": layer,
        "wall_loops": max(3, math.ceil(wall / nozzle)),
        "top_bottom_layers": max(4, math.ceil(wall / layer)),
        "infill_trials_pct": [5, 10],
        "hollow": (
            "Try 0% infill only after checking every closing layer for unsupported spans. "
            "For a sphere compare two hollow hemispheres printed rim down. Check the crown and joint."
        ),
        "surface": (
            "Move the seam off the visible face. Use finer layers on curves, coarser on straight sections. "
            + ("Reorient or split before adding local supports away from detail." if supports else
               "Inspect islands and bridges in the sliced layers before ruling out supports.")
        ),
        "details": (
            "Check fine and detached features individually. Thicken fragile connections or print separately."
            + (" Keep separate bodies aligned and compare tool changes and purge waste." if tools > 1 else "")
        ),
        "compare": (
            "Compare the sliced surface, closure, supports, time and grams on the same printer preset. "
            "Reject missing detail or unsupported roofs before choosing the lighter, faster variant."
        ),
    }


def validate_mesh(
    path: Path,
    *,
    safe_volume: bool = True,
    profile: PrinterProfile | None = None,
    bed_mm: tuple[float, float, float] | list[float] | None = None,
    safe_bed_mm: tuple[float, float, float] | list[float] | None = None,
    nozzle_mm: float | None = None,
    min_wall_mm: float | None = None,
    overhang_deg: float | None = None,
    seed: int = 42,
) -> dict[str, Any]:
    try:
        import numpy as np
        import trimesh
    except ImportError as e:
        return {"ok": False, "tool": "u1-dfam", "error": f"missing dependency: {e}"}

    if profile is None:
        profile, _, _ = load_profile()

    nominal_bed = tuple(float(x) for x in (bed_mm or profile.bed_mm))
    safe_bed = tuple(float(x) for x in (safe_bed_mm or profile.safe_bed_mm))
    nozzle = float(nozzle_mm if nozzle_mm is not None else profile.nozzle_mm)
    nominal_wall = round(nozzle * 2.0, 3)
    if nozzle_mm is None:
        nominal_wall = max(nominal_wall, profile.min_wall_mm)
    min_wall_threshold = float(min_wall_mm if min_wall_mm is not None else nominal_wall)
    overhang_limit = float(overhang_deg if overhang_deg is not None else profile.overhang_deg)

    path = path.resolve()
    if not path.is_file():
        return {"ok": False, "tool": "u1-dfam", "error": f"mesh not found: {path}"}

    if not (math.isfinite(nozzle) and nozzle >= 0.01 and math.isfinite(min_wall_threshold) and min_wall_threshold > 0):
        return {"ok": False, "tool": "u1-dfam", "error": "invalid nozzle or wall threshold"}
    try:
        bodies = _load_bodies(path)
        mesh = bodies[0].mesh if len(bodies) == 1 else trimesh.util.concatenate([p.mesh for p in bodies])
    except Exception as exc:
        return {"ok": False, "tool": "u1-dfam", "error": f"cannot read geometry: {exc}"}
    issues: list[dict[str, Any]] = []
    bbox = mesh.bounds
    size = (mesh.extents if mesh.extents is not None else np.zeros(3)).tolist()

    limit = safe_bed if safe_volume else nominal_bed
    fits_safe = all(size[i] <= safe_bed[i] + 1e-6 for i in range(3))
    fits_nominal = all(size[i] <= nominal_bed[i] + 1e-6 for i in range(3))
    fits = all(size[i] <= limit[i] + 1e-6 for i in range(3))

    if not fits:
        issues.append(
            {
                "code": "bbox_exceeds_volume",
                "severity": "error",
                "detail": (
                    f"extents {[round(x, 3) for x in size]} mm exceed "
                    f"{'safe' if safe_volume else 'nominal'} volume {list(limit)} mm ({profile.name})"
                ),
            }
        )
    if not fits_nominal:
        issues.append(
            {
                "code": "bbox_exceeds_nominal",
                "severity": "error",
                "detail": f"geometry does not fit {profile.name} nominal envelope {list(nominal_bed)} mm",
            }
        )

    watertight = bool(mesh.is_watertight)
    winding = bool(getattr(mesh, "is_winding_consistent", True))
    volume = float(mesh.volume) if watertight else 0.0
    if not watertight:
        issues.append({"code": "not_watertight", "severity": "error", "detail": "mesh is not manifold/watertight"})
    if not winding:
        issues.append({"code": "bad_winding", "severity": "error", "detail": "inconsistent face winding / inverted normals"})
    if watertight and any(body.mesh.volume <= 0 for body in bodies):
        issues.append({"code": "non_positive_volume", "severity": "error", "detail": f"volume={volume}"})

    # Overhangs & bed contact area.
    z_up = np.array([0.0, 0.0, 1.0])
    dots = np.clip(mesh.face_normals.dot(z_up), -1.0, 1.0)
    angle_from_up = np.degrees(np.arccos(dots))
    # 0° = facing up, 90° = vertical wall, 135° = 45° overhang, 180° = facing down.
    overhang_mask = angle_from_up > (90.0 + overhang_limit)
    zmin = float(mesh.bounds[0, 2])
    # A shallow curved surface (e.g. the pole of a sphere) is not a flat footprint.
    on_bed = np.all(mesh.triangles[:, :, 2] <= zmin + 1e-5, axis=1)
    facing_down = dots < -0.95
    bed_contact_mask = on_bed & facing_down
    bed_contact_area = float(mesh.area_faces[bed_contact_mask].sum()) if bed_contact_mask.any() else 0.0

    overhang_mask = overhang_mask & ~bed_contact_mask
    overhang_area = float(mesh.area_faces[overhang_mask].sum()) if overhang_mask.any() else 0.0
    max_overhang = float(angle_from_up[overhang_mask].max()) if overhang_mask.any() else 0.0
    needs_supports = overhang_area > 1.0
    if needs_supports:
        support_note = (
            " (optionally a different material on another toolhead)."
            if profile.extruders > 1
            else "."
        )
        issues.append(
            {
                "code": "overhangs",
                "severity": "warning",
                "detail": (
                    f"{overhang_area:.1f} mm² of faces steeper than {overhang_limit}° from vertical "
                    f"(max {max_overhang:.1f}° from +Z). Reorient, add chamfers, or plan supports{support_note}"
                ),
            }
        )

    if max(size[0], size[1]) >= 15.0 and bed_contact_area < 16.0:
        issues.append(
            {
                "code": "small_bed_contact",
                "severity": "warning",
                "detail": (
                    f"bed contact area is only {bed_contact_area:.1f} mm²; "
                    "add a flat resting face, reorient, or enable a brim."
                ),
            }
        )

    min_wall = None
    wall_at = None
    body_reports = []
    for body in bodies:
        if body.tool and body.tool not in profile.valid_tools():
            issues.append({"code": "invalid_tool", "severity": "error",
                           "detail": f"{body.name}: {body.tool} unavailable on {profile.name}"})
        # A tiny wing in a toolmap must receive the same sampling budget as the whole sculpture.
        thickness, at = _min_wall_mm(body.mesh, seed=seed) if body.mesh.is_watertight else (None, None)
        body_reports.append({"name": body.name, "tool": body.tool,
                             "touchscreen": profile.tool_info(body.tool)["display"]
                             if body.tool in profile.valid_tools() else None,
                             "min_wall_mm": None if thickness is None else round(thickness, 3),
                             "min_wall_at_mm": at})
        if thickness is None and body.mesh.is_watertight:
            issues.append({"code": "wall_unmeasured", "severity": "warning",
                           "detail": f"{body.name}: no reliable opposing-wall sample. Inspect sliced layers."})
        if thickness is not None and (min_wall is None or thickness < min_wall):
            min_wall, wall_at = thickness, at
        if thickness is not None and thickness + 1e-5 < min_wall_threshold:
            issues.append(
                {
                    "code": "thin_wall",
                    "severity": "error",
                    "detail": (
                        f"{body.name}: min wall ≈ {thickness:.2f} mm at {at} "
                        f"(need ≥ {min_wall_threshold:.2f} mm for {nozzle} mm nozzle / 2 perimeters)"
                    ),
                }
            )

    errors = [i for i in issues if i["severity"] == "error"]
    report: dict[str, Any] = {
        "ok": len(errors) == 0,
        "tool": "u1-dfam",
        "src": str(path),
        "units": "mm",
        "printer": profile.name,
        "bed_mm": list(nominal_bed),
        "safe_bed_mm": list(safe_bed),
        "watertight": watertight,
        "winding_consistent": winding,
        "volume_mm3": round(volume, 3),
        "area_mm2": round(float(mesh.area), 3),
        "bed_contact_area_mm2": round(bed_contact_area, 2),
        "bbox_min_mm": [round(float(x), 3) for x in bbox[0]],
        "bbox_max_mm": [round(float(x), 3) for x in bbox[1]],
        "extents_mm": [round(float(x), 3) for x in size],
        "triangle_count": int(mesh.faces.shape[0]),
        "fits_safe_bed": fits_safe,
        "fits_nominal_bed": fits_nominal,
        "fits_safe_250": fits_safe if safe_bed == SAFE_BED else all(size[i] <= SAFE_BED[i] + 1e-6 for i in range(3)),
        "fits_nominal_270": fits_nominal if nominal_bed == NOMINAL_BED else all(size[i] <= NOMINAL_BED[i] + 1e-6 for i in range(3)),
        "overhang": {
            "threshold_deg": overhang_limit,
            "area_mm2": round(overhang_area, 2),
            "max_angle_from_up_deg": round(max_overhang, 2),
            "needs_supports": needs_supports,
        },
        "min_wall_mm": None if min_wall is None else round(min_wall, 3),
        "min_wall_at_mm": wall_at,
        "min_wall_threshold_mm": min_wall_threshold,
        "nozzle_mm": nozzle,
        "bodies": body_reports,
        "decorative_strategy": _decorative_strategy(nozzle, min_wall_threshold, needs_supports, profile.extruders),
        "issues": issues,
        "hint": (
            None
            if not issues
            else "Fix errors in CAD or mesh. Review warnings and inspect the sliced layers."
        ),
    }
    return report


def _sample_surface_deterministic(mesh, samples: int, seed: int):
    import numpy as np

    areas = np.asarray(mesh.area_faces, dtype=np.float64)
    total = float(areas.sum())
    if total <= 0.0 or len(areas) == 0:
        return np.empty((0, 3), dtype=np.float64), np.empty((0,), dtype=np.int64)

    probs = areas / total
    rng = np.random.default_rng(seed)
    face_idx = rng.choice(len(areas), size=samples, p=probs)

    tris = mesh.triangles[face_idx]
    u = rng.random(samples)
    v = rng.random(samples)
    flip = (u + v) > 1.0
    u[flip] = 1.0 - u[flip]
    v[flip] = 1.0 - v[flip]
    w = 1.0 - u - v

    # Pull points slightly toward triangle centroids so edge grazing rays are avoided.
    shrink = 0.92
    w = w * shrink + (1.0 - shrink) / 3.0
    u = u * shrink + (1.0 - shrink) / 3.0
    v = v * shrink + (1.0 - shrink) / 3.0

    points = (
        w[:, None] * tris[:, 0, :]
        + u[:, None] * tris[:, 1, :]
        + v[:, None] * tris[:, 2, :]
    )
    return points, face_idx


def _raycast_numpy_fallback(mesh, origins, directions):
    """Pure-NumPy Möller–Trumbore ray-triangle intersector (used only if rtree is missing)."""
    import numpy as np

    tris = np.asarray(mesh.triangles, dtype=np.float64)
    v0 = tris[:, 0, :]
    e1 = tris[:, 1, :] - v0
    e2 = tris[:, 2, :] - v0
    eps = 1e-9

    locs: list[np.ndarray] = []
    ray_ids: list[int] = []
    tri_ids: list[int] = []

    for r_idx in range(len(origins)):
        orig = origins[r_idx]
        d = directions[r_idx]
        h = np.cross(d, e2)
        a = np.einsum("ij,ij->i", e1, h)
        valid = np.abs(a) > eps
        if not np.any(valid):
            continue
        f = np.zeros_like(a)
        f[valid] = 1.0 / a[valid]
        s = orig - v0
        u = f * np.einsum("ij,ij->i", s, h)
        valid &= (u >= 0.0) & (u <= 1.0)
        if not np.any(valid):
            continue
        q = np.cross(s, e1)
        v = f * np.einsum("j,ij->i", d, q)
        valid &= (v >= 0.0) & (u + v <= 1.0)
        if not np.any(valid):
            continue
        t = f * np.einsum("ij,ij->i", e2, q)
        valid &= t > 1e-6
        if not np.any(valid):
            continue
        cand_tris = np.flatnonzero(valid)
        best = int(cand_tris[int(np.argmin(t[cand_tris]))])
        best_t = float(t[best])
        locs.append(orig + d * best_t)
        ray_ids.append(r_idx)
        tri_ids.append(best)

    if not ray_ids:
        return np.empty((0, 3), dtype=np.float64), np.empty((0,), dtype=np.int64), np.empty((0,), dtype=np.int64)
    return np.asarray(locs, dtype=np.float64), np.asarray(ray_ids, dtype=np.int64), np.asarray(tri_ids, dtype=np.int64)


def _first_hits(mesh, origins, directions):
    """Keep triangle IDs across the native acceleration structure, or batch the R-tree queries."""
    import numpy as np

    if len(mesh.faces) > 5000:
        try:
            import manifold3d as md

            solid = md.Manifold(md.Mesh64(
                np.ascontiguousarray(mesh.vertices, dtype=np.float64),
                np.ascontiguousarray(mesh.faces, dtype=np.uint64),
                face_id=np.arange(len(mesh.faces), dtype=np.uint64),
            ))
            if not solid.is_empty() and solid.status() == md.Error.NoError:
                endpoints = origins + directions * (mesh.scale + 1)
                hits = []
                for i, (start, end) in enumerate(zip(origins, endpoints)):
                    ray = solid.ray_cast(start, end)
                    if ray:
                        hits.append((ray[0].position, i, ray[0].face_id))
                if hits:
                    return tuple(np.asarray(column) for column in zip(*hits))
        except (ImportError, AttributeError, TypeError, ValueError, RuntimeError):
            # Older manifold3d builds do not offer Mesh64 / ray_cast.
            pass

    batch = max(1, 200_000 // len(mesh.faces))
    chunks = []
    for start in range(0, len(origins), batch):
        span = slice(start, start + batch)
        loc, ray, face = mesh.ray.intersects_location(origins[span], directions[span], multiple_hits=False)
        chunks.append((loc, ray + start, face))
    return tuple(np.concatenate(column) for column in zip(*chunks))


def _min_wall_mm(
    mesh,
    samples: int = 600,
    seed: int = 42,
    opposing_dot_max: float = -0.5,
) -> tuple[float | None, list[float] | None]:
    """Estimate minimum opposing-wall thickness deterministically.

    Only counts rays that strike a genuinely opposing surface (`dot(n_start, n_hit) < -0.5`)
    on a non-adjacent triangle, preventing false thin-wall alarms on convex corners, chamfers,
    fillets, and faceted cylinder walls.
    """
    import numpy as np

    try:
        points, face_idx = _sample_surface_deterministic(mesh, samples, seed)
    except Exception:
        return None, None
    if len(face_idx) == 0:
        return None, None

    normals = mesh.face_normals[face_idx]
    origins = points - normals * 1e-3
    try:
        hits = _first_hits(mesh, origins, -normals)
    except Exception:
        if len(mesh.faces) <= 5000:
            hits = _raycast_numpy_fallback(mesh, origins, -normals)
        else:
            return None, None
    locations, index_ray, index_tri = hits
    if len(index_ray) == 0:
        return None, None

    src_tri = face_idx[index_ray]
    src_normals = normals[index_ray]
    hit_normals = mesh.face_normals[index_tri]

    # Test adjacency only for the sampled pairs. Building the complete Python
    # adjacency set can cost hundreds of MB on an image-generated sculpture.
    same_vertex = mesh.faces[src_tri, :, None] == mesh.faces[index_tri, None, :]
    non_adjacent = same_vertex.any(axis=2).sum(axis=1) < 2
    # The numerical nudge into the surface isn't part of the measured thickness.
    dists = np.linalg.norm(locations - points[index_ray], axis=1)
    dots = np.einsum("ij,ij->i", src_normals, hit_normals)

    mask = (dists > 1e-3) & (dots < opposing_dot_max) & non_adjacent
    if not np.any(mask):
        return None, None

    kept = dists[mask]
    i = int(np.argmin(kept))
    at = locations[mask][i]
    return float(kept[i]), [round(float(x), 3) for x in at]


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    p = argparse.ArgumentParser(prog="u1 dfam")
    p.add_argument("src", type=Path)
    p.add_argument("--allow-full-bed", action="store_true", help="check against nominal bed instead of safe bed margin")
    p.add_argument("--bed", default=None, help="override nominal bed X,Y,Z in mm")
    p.add_argument("--nozzle", type=float, default=None, help="override nozzle diameter in mm")
    p.add_argument("--min-wall", type=float, default=None, help="override minimum wall thickness in mm")
    p.add_argument("--overhang", type=float, default=None, help="override max overhang angle from vertical in deg")
    p.add_argument("--profile", type=Path, default=None, help="explicit printer profile JSON path")
    args = p.parse_args(argv)

    profile, _, _ = load_profile(explicit_path=args.profile)
    bed_override = parse_vec3(args.bed) if args.bed else None
    safe_override = [max(10.0, b - 15.0) for b in bed_override] if bed_override else None
    return emit(
        validate_mesh(
            args.src,
            safe_volume=not args.allow_full_bed,
            profile=profile,
            bed_mm=bed_override,
            safe_bed_mm=safe_override,
            nozzle_mm=args.nozzle,
            min_wall_mm=args.min_wall,
            overhang_deg=args.overhang,
        )
    )
