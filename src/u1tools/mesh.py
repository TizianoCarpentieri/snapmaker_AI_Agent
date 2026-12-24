"""CPU mesh operations. Only explicit voxelization resamples the surface."""
from __future__ import annotations

import argparse
import io
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import trimesh

from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root
from u1tools.profile import PrinterProfile, load_profile


def load_mesh(source: Path) -> trimesh.Trimesh:
    """Bake world transforms before converting units. STL and OBJ are assumed mm."""
    fmt = source.suffix.lower().lstrip(".")
    if fmt not in {"stl", "obj", "3mf", "glb"}:
        raise ValueError("Expected an STL, OBJ, 3MF or self-contained GLB file")
    # No external material, texture or buffer lookups for downloaded meshes.
    with source.open("rb") as stream:
        scene = trimesh.load_scene(stream, file_type=fmt, process=False, resolver={},
                                   skip_materials=True, group_material=False, split_objects=True)
    parts = []
    for item in scene.dump():
        if not isinstance(item, trimesh.Trimesh) or item.is_empty:
            continue
        if (not np.isfinite(item.vertices).all() or item.faces.min() < 0
                or item.faces.max() >= len(item.vertices)):
            raise ValueError("Invalid vertex coordinates or triangle indices")
        # Weld seams per instance, preserving distinct parts even when touching.
        part = trimesh.Trimesh(item.vertices, item.faces, process=False)
        part.merge_vertices()
        parts.append(part)
    if not parts:
        raise ValueError("Input contains no triangle mesh")
    mesh = trimesh.util.concatenate(parts)
    if fmt == "3mf":
        units = scene.metadata.get("units") or scene.units or "mm"
        mesh.apply_scale(trimesh.units.unit_conversion(units, "mm"))
    elif fmt == "glb":
        # glTF uses metres with Y up. Rotate to the print coordinate frame.
        mesh.apply_transform(trimesh.transformations.rotation_matrix(math.pi / 2, [1, 0, 0]))
        mesh.apply_scale(1000)
    return mesh


def _summary(mesh: trimesh.Trimesh) -> dict[str, Any]:
    return {
        "triangles": len(mesh.faces),
        "watertight": bool(mesh.is_watertight),
        "winding_consistent": bool(mesh.is_winding_consistent),
        "volume_mm3": float(mesh.volume) if mesh.is_watertight else None,
        "bounds_mm": mesh.bounds.tolist(),
        "extents_mm": mesh.extents.tolist(),
    }


def _shell_inside_outer(shell: trimesh.Trimesh, outer: trimesh.Trimesh) -> bool:
    """Robustly check if a cavity shell lies inside an enclosing outer shell."""
    tol = max(1e-4, float(np.max(outer.extents)) * 1e-4)
    if not (np.all(shell.bounds[0] >= outer.bounds[0] - tol)
            and np.all(shell.bounds[1] <= outer.bounds[1] + tol)):
        return False
    center = shell.bounds.mean(axis=0)
    verts = np.asarray(shell.vertices, dtype=np.float64)
    probes = [center]
    if len(verts):
        step = max(1, len(verts) // 8)
        sample = verts[::step][:8]
        probes.append(sample.mean(axis=0))
        dirs = center - sample
        norms = np.linalg.norm(dirs, axis=1, keepdims=True)
        nudge = min(tol * 0.5, 1e-3)
        nudged = sample + np.where(norms > 1e-12, dirs / np.maximum(norms, 1e-12) * nudge, 0.0)
        probes.extend(nudged)
    try:
        return bool(np.any(outer.contains(np.asarray(probes, dtype=np.float64))))
    except Exception:
        return False


def _strip_internal_voids(mesh: trimesh.Trimesh, *, drop_micro_specks: bool = False) -> tuple[trimesh.Trimesh, int]:
    """Remove negative-volume trapped cavity shells (and optional sub-millimetre QEM specks)."""
    shells = mesh.split(only_watertight=False, repair=False)
    if len(shells) <= 1:
        return mesh, 0
    pos_vols = [float(s.volume) for s in shells if s.is_watertight and s.volume > 0]
    speck_vol = max(1e-3, max(pos_vols) * 1e-7) if (drop_micro_specks and pos_vols) else 0.0
    kept = []
    for s in shells:
        if s.is_watertight and s.volume <= 0:
            continue
        if drop_micro_specks and s.is_watertight and len(s.faces) <= 8 and float(s.volume) < speck_vol:
            continue
        kept.append(s)
    removed = len(shells) - len(kept)
    if not kept or removed == 0:
        return mesh, 0
    return trimesh.util.concatenate(kept), removed


def _bodies(mesh: trimesh.Trimesh, *, repair: bool) -> list[trimesh.Trimesh]:
    """Keep inner shells of hollow solids with their outer wall."""
    if repair:
        mask = mesh.unique_faces() & mesh.nondegenerate_faces()
        if not bool(mask.all()):
            cleaned = mesh.copy()
            cleaned.update_faces(mask)
            cleaned.remove_unreferenced_vertices()
            # Never punch a hole into an already-watertight mesh by dropping a sliver triangle.
            if cleaned.is_watertight or not mesh.is_watertight:
                mesh = cleaned
    shells = mesh.split(only_watertight=False, repair=False)
    if not len(shells):
        raise ValueError("No non-degenerate triangles remain")
    groups: list[list[trimesh.Trimesh]] = []
    for shell in sorted(shells, key=lambda s: -float(np.prod(s.extents))):
        if repair:
            if not shell.is_winding_consistent:
                trimesh.repair.fix_winding(shell)
            if not shell.is_watertight:
                trimesh.repair.fill_holes(shell)
        # Do not flip a void's normals or turn it into another printable body.
        if shell.is_watertight:
            for group in reversed(groups):
                outer = group[0]
                if (outer.is_watertight and shell.volume * outer.volume < 0
                        and _shell_inside_outer(shell, outer)):
                    group.append(shell)
                    break
            else:
                groups.append([shell])
        else:
            groups.append([shell])
    bodies = []
    for group in groups:
        body = trimesh.util.concatenate(group)
        if repair and body.is_watertight and body.volume < 0:
            body.invert()
        bodies.append(body)
    # Stable geometric order for both inspection and assignment, independent of file names.
    return sorted(bodies, key=lambda b: (
        -float(abs(b.volume) if b.is_watertight else np.prod(b.extents)),
        *b.bounds.ravel(), len(b.faces),
    ))


def _solid(mesh: trimesh.Trimesh):
    import manifold3d as md

    if mesh.is_empty or not mesh.is_volume:
        raise ValueError("Expected a closed, consistently wound solid. Try mesh repair or explicit mesh voxel.")
    solid = md.Manifold(md.Mesh(
        vert_properties=np.array(mesh.vertices, dtype=np.float32, order="C"),
        tri_verts=np.array(mesh.faces, dtype=np.uint32, order="C"),
    ))
    if solid.status() != md.Error.NoError or solid.is_empty():
        raise ValueError(f"Invalid manifold ({solid.status()}). Inspect the source or try mesh voxel.")
    return solid


def _as_mesh(solid) -> trimesh.Trimesh:
    if solid.is_empty():
        raise ValueError(f"Mesh operation returned no volume ({solid.status()})")
    raw = solid.to_mesh()
    return trimesh.Trimesh(raw.vert_properties[:, :3], raw.tri_verts, process=False)


def _positive(value: float, name: str) -> float:
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be finite and positive")
    return value


def _edit(mesh: trimesh.Trimesh, *, largest=False, cut_mm=0.0, height_mm=None,
          max_mm=None, repair=False) -> tuple[trimesh.Trimesh, dict]:
    bodies = _bodies(mesh, repair=repair)
    kept = bodies[:1] if largest else bodies
    if height_mm is not None:
        _positive(height_mm, "height-mm")
    if cut_mm:
        _positive(cut_mm, "cut-mm")
        # For a requested final H, removing D mm means starting at H + D.
        low = min(part.bounds[0, 2] for part in kept)
        high = max(part.bounds[1, 2] for part in kept)
        factor = 1 if height_mm is None else (height_mm + cut_mm) / (high - low)
        # A single world plane, with no union or per-body re-seating of details.
        trimmed = []
        for part in kept:
            part.apply_translation([0, 0, -low])
            part.apply_scale(factor)
            if part.bounds[1, 2] <= cut_mm:
                raise ValueError("Cut would erase a whole body. Reduce cut-mm or split first.")
            if part.bounds[0, 2] < cut_mm:
                part = _as_mesh(_solid(part).trim_by_plane((0, 0, 1), cut_mm))
            trimmed.append(part)
        kept = trimmed
    for body in kept:
        _solid(body)
    mesh = trimesh.util.concatenate(kept)
    if cut_mm:
        mesh.apply_translation([0, 0, -mesh.bounds[0, 2]])
    if height_mm is not None:
        mesh.apply_scale(height_mm / mesh.extents[2])
    elif max_mm is not None:
        mesh.apply_scale(_positive(max_mm, "max-mm") / max(mesh.extents))
    return mesh, {"input_bodies": len(bodies), "removed_bodies": len(bodies) - len(kept)}


def _check_path(output: Path, *inputs: Path) -> None:
    if output.suffix.lower() != ".stl":
        raise ValueError("Output must be an STL file")
    if any(output.resolve() == src.resolve() or (output.exists() and output.samefile(src))
           for src in inputs):
        raise ValueError("Output must be different from all source files")


def _separate_stl_pinches(mesh: trimesh.Trimesh) -> trimesh.Trimesh | None:
    """Resolve float32 STL vertex merges that create 4-face pinch edges on a valid solid."""
    import manifold3d as md

    solid = md.Manifold(md.Mesh(
        vert_properties=np.ascontiguousarray(mesh.vertices, dtype=np.float32),
        tri_verts=np.ascontiguousarray(mesh.faces, dtype=np.uint32),
    ))
    if solid.status() != md.Error.NoError or solid.is_empty():
        return None
    raw = solid.to_mesh()
    v = np.array(raw.vert_properties[:, :3], dtype=np.float64)
    f = np.array(raw.tri_verts, dtype=np.int64)
    if len(v) == 0:
        return None
    fixed = trimesh.Trimesh(v, f, process=False)
    max_ext = float(np.max(fixed.extents))
    if max_ext <= 0:
        return None
    quant = np.round(v / max_ext, 5)
    _, inv, counts = np.unique(quant, axis=0, return_inverse=True, return_counts=True)
    dup = counts[inv] > 1
    if not np.any(dup):
        return None
    z_floor = float(v[:, 2].min())
    delta = fixed.vertex_normals[dup] * (max_ext * 1e-4)
    # Keep flat Z=0 bed-contact vertices coplanar so pinch separation never breaks bed_contact_area_mm2.
    on_floor = v[dup, 2] <= z_floor + 1e-4
    delta[on_floor, 2] = 0.0
    v[dup] -= delta
    v[:, 2] = np.maximum(v[:, 2], z_floor)
    return trimesh.Trimesh(v, f, process=False)


def _export(mesh: trimesh.Trimesh, output: Path, *inputs: Path) -> dict:
    _check_path(output, *inputs)
    data = trimesh.exchange.stl.export_stl(mesh)
    # STL quantizes vertices to float32. Validate that the actual file still
    # forms a solid, especially around thin details and coplanar interfaces.
    stored = trimesh.load_mesh(io.BytesIO(data), file_type="stl")
    if not stored.is_volume and mesh.is_volume:
        separated = _separate_stl_pinches(stored)
        if separated is not None:
            data = trimesh.exchange.stl.export_stl(separated)
            stored = trimesh.load_mesh(io.BytesIO(data), file_type="stl")
    _solid(stored)
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_bytes(data)
    return {"ok": True, "tool": "u1-mesh", "output": str(output), **_summary(stored)}


def _voxel_boundary_mesh(mask: np.ndarray, lo: np.ndarray, step: float, z_floor: float) -> trimesh.Trimesh:
    """Extract an oriented watertight boundary surface from a 3D boolean occupancy grid."""
    nx, ny, nz = mask.shape
    padded = np.pad(mask, 1, mode="constant", constant_values=False)
    c = padded[1:-1, 1:-1, 1:-1]

    def _faces(cond: np.ndarray, axis: int, sign: int) -> np.ndarray:
        coords = np.argwhere(cond)
        if len(coords) == 0:
            return np.zeros((0, 4, 3), dtype=np.int32)
        x, y, z = coords[:, 0], coords[:, 1], coords[:, 2]
        if axis == 0:
            x0 = x + (1 if sign > 0 else 0)
            pts = [(x0, y, z), (x0, y + 1, z), (x0, y + 1, z + 1), (x0, y, z + 1)] if sign > 0 else \
                  [(x0, y, z), (x0, y, z + 1), (x0, y + 1, z + 1), (x0, y + 1, z)]
        elif axis == 1:
            y0 = y + (1 if sign > 0 else 0)
            pts = [(x, y0, z), (x, y0, z + 1), (x + 1, y0, z + 1), (x + 1, y0, z)] if sign > 0 else \
                  [(x, y0, z), (x + 1, y0, z), (x + 1, y0, z + 1), (x, y0, z + 1)]
        else:
            z0 = z + (1 if sign > 0 else 0)
            pts = [(x, y, z0), (x + 1, y, z0), (x + 1, y + 1, z0), (x, y + 1, z0)] if sign > 0 else \
                  [(x, y, z0), (x, y + 1, z0), (x + 1, y + 1, z0), (x + 1, y, z0)]
        return np.stack([np.stack(p, axis=1) for p in pts], axis=1)

    quads = np.concatenate([
        _faces(c & ~padded[2:, 1:-1, 1:-1], 0, +1),
        _faces(c & ~padded[:-2, 1:-1, 1:-1], 0, -1),
        _faces(c & ~padded[1:-1, 2:, 1:-1], 1, +1),
        _faces(c & ~padded[1:-1, :-2, 1:-1], 1, -1),
        _faces(c & ~padded[1:-1, 1:-1, 2:], 2, +1),
        _faces(c & ~padded[1:-1, 1:-1, :-2], 2, -1),
    ], axis=0)
    if len(quads) == 0:
        raise ValueError("Solidification core is empty. Reduce --erode-mm or inspect input shell.")
    flat = quads.reshape(-1, 3)
    keys = (flat[:, 0].astype(np.int64) * (ny + 2) + flat[:, 1]) * (nz + 2) + flat[:, 2]
    uniq, inv = np.unique(keys, return_inverse=True)
    vz = (uniq % (nz + 2)).astype(np.float32)
    vy = ((uniq // (nz + 2)) % (ny + 2)).astype(np.float32)
    vx = (uniq // ((ny + 2) * (nz + 2))).astype(np.float32)
    verts = np.column_stack([vx * step + lo[0], vy * step + lo[1], vz * step + lo[2]])
    # Extend bottom core vertices slightly below Z floor so boolean + flat plane trim seals Z=0 cleanly.
    verts[verts[:, 2] <= z_floor + step * 1.1, 2] = z_floor - 0.4
    q_idx = inv.reshape(-1, 4).astype(np.uint32)
    faces = np.vstack([q_idx[:, [0, 1, 2]], q_idx[:, [0, 2, 3]]])
    return trimesh.Trimesh(verts, faces, process=False)


def solidify_hollow(mesh: trimesh.Trimesh, *, grid_n: int = 260, erode_mm: float = 2.6,
                    cut_mm: float = 0.4, level_tilt: bool = False,
                    height_mm: float | None = None) -> tuple[trimesh.Trimesh, dict]:
    """Fill an open-bottom hollow narrow-band DC shell losslessly via boolean union with an eroded interior core.

    Leaves 100% of exterior surface triangles untouched while converting hollow thin shells
    into watertight solid volumes with a flat circular bed contact at Z=0.
    """
    from scipy.ndimage import binary_dilation, binary_erosion, binary_fill_holes, label

    _positive(erode_mm, "erode-mm")
    if cut_mm < 0 or not math.isfinite(cut_mm):
        raise ValueError("cut-mm must be finite and non-negative")
    if not 32 <= grid_n <= 512:
        raise ValueError("grid-n must be between 32 and 512")

    work = mesh.copy()
    input_vol = float(work.volume) if work.is_watertight else None
    leveled_deg = 0.0
    if level_tilt:
        # Fit the bottom pedestal rim plane across 36 azimuthal sectors via SVD (robust even on hollow DC shells).
        bmin0, bmax0 = work.bounds
        h0 = float(bmax0[2] - bmin0[2])
        v0 = np.asarray(work.vertices, dtype=np.float64)
        vl = v0[v0[:, 2] < float(bmin0[2]) + max(6.0, h0 * 0.15)]
        if len(vl) >= 120:
            cx, cy = float(np.median(vl[:, 0])), float(np.median(vl[:, 1]))
            ang_v = np.arctan2(vl[:, 1] - cy, vl[:, 0] - cx)
            rim_pts = []
            for sector in range(36):
                a0 = -math.pi + sector * (2.0 * math.pi / 36.0)
                sel = (ang_v >= a0) & (ang_v < a0 + (2.0 * math.pi / 36.0))
                if int(np.sum(sel)) >= 5:
                    pts_s = vl[sel]
                    k = max(0, int(0.02 * len(pts_s)))
                    rim_pts.append(pts_s[int(np.argpartition(pts_s[:, 2], k)[k])])
            if len(rim_pts) >= 12:
                rim = np.asarray(rim_pts, dtype=np.float64)
                _, _, vh = np.linalg.svd(rim - rim.mean(axis=0))
                avg_n = vh[-1]
                if avg_n[2] < 0:
                    avg_n = -avg_n
                target_n = np.array([0.0, 0.0, 1.0])
                axis = np.cross(avg_n, target_n)
                sin_a = float(np.linalg.norm(axis))
                cos_a = float(np.clip(np.dot(avg_n, target_n), -1.0, 1.0))
                ang = float(np.arctan2(sin_a, cos_a))
                if sin_a > 1e-5 and math.degrees(ang) <= 25.0:
                    leveled_deg = round(math.degrees(ang), 2)
                    work.apply_transform(trimesh.transformations.rotation_matrix(ang, axis / sin_a))

    bmin, bmax = work.bounds
    ext = bmax - bmin
    target_h = _positive(height_mm, "height-mm") if height_mm is not None else float(ext[2])
    pad = max(2.0, float(np.max(ext)) * 0.025)
    lo = bmin - pad
    span = (bmax + pad) - lo
    step = float(np.max(span)) / (grid_n - 1)
    nx = int(math.ceil(span[0] / step)) + 1
    ny = int(math.ceil(span[1] / step)) + 1
    nz = int(math.ceil(span[2] / step)) + 1

    pts = np.vstack([work.vertices, work.triangles_center])
    if len(pts) < 4_000_000:
        sample_n = min(2_000_000, max(200_000, len(work.faces) * 2))
        extra, _ = trimesh.sample.sample_surface(work, sample_n)
        pts = np.vstack([pts, extra])
    ijk = np.floor((pts - lo) / step).astype(np.int32)
    ijk[:, 0] = np.clip(ijk[:, 0], 0, nx - 1)
    ijk[:, 1] = np.clip(ijk[:, 1], 0, ny - 1)
    ijk[:, 2] = np.clip(ijk[:, 2], 0, nz - 1)

    occ = np.zeros((nx, ny, nz), dtype=bool)
    occ[ijk[:, 0], ijk[:, 1], ijk[:, 2]] = True
    occ = binary_dilation(occ, iterations=1)

    # 2D Z-slice hole filling closes wide open-bottom cavities without filling exterior concavities.
    filled = np.zeros_like(occ)
    for k in range(nz):
        if np.any(occ[:, :, k]):
            filled[:, :, k] = binary_fill_holes(occ[:, :, k])

    erode_vox = max(2, int(round(erode_mm / step))) + 1
    core = binary_erosion(filled, iterations=erode_vox)

    # Bridge only the inner bottom opening flush to Z floor using each slice's own eroded section
    # so narrow waists above the pedestal rim are never poked by a wider lower disk.
    z0_k = int(round((bmin[2] - lo[2]) / step))
    k_lo = max(0, z0_k)
    cap_band = min(3.0, float(ext[2]) * 0.05)
    bridge_band = min(10.0, float(ext[2]) * 0.12)
    k_ref = min(nz - 1, z0_k + max(1, int(round(min(2.0, cap_band) / step))))
    k_cap_end = min(nz, z0_k + max(2, int(round(cap_band / step))))
    k_bridge_end = min(nz - 1, z0_k + max(3, int(round(bridge_band / step))))

    base_disk = binary_erosion(filled[:, :, k_ref], iterations=max(2, erode_vox))
    for k in range(k_lo, k_cap_end):
        core[:, :, k] |= base_disk
    for k in range(k_cap_end, k_bridge_end + 1):
        if np.any(filled[:, :, k]):
            core[:, :, k] |= binary_erosion(filled[:, :, k], iterations=max(2, erode_vox))
    if k_lo > 0:
        core[:, :, :k_lo] = False

    # Drop isolated floating micro-voxel specks created by erosion in narrow appendages
    # while keeping every substantial interior core region (e.g. head + torso split across a narrow neck).
    labels, n_comp = label(core)
    if n_comp > 1:
        counts = np.bincount(labels.ravel())
        counts[0] = 0
        largest_lbl = int(np.argmax(counts))
        min_keep_vox = max(27, int(round(10.0 / (step ** 3))))
        keep_labels = {lbl for lbl in range(1, n_comp + 1) if int(counts[lbl]) >= min_keep_vox}
        keep_labels.add(largest_lbl)
        core = np.isin(labels, list(keep_labels))

    import manifold3d as md

    core_mesh = _voxel_boundary_mesh(core, lo, step, float(bmin[2]))
    # Voxel boundaries can contain valid diagonal 4-face edges that manifold3d resolves in C++.
    sol_core = md.Manifold(md.Mesh(
        vert_properties=np.ascontiguousarray(core_mesh.vertices, dtype=np.float32),
        tri_verts=np.ascontiguousarray(core_mesh.faces, dtype=np.uint32),
    ))
    if sol_core.status() != md.Error.NoError or sol_core.is_empty():
        raise ValueError(f"Invalid solidification core manifold ({sol_core.status()}).")
    sol_orig = _solid(work)
    united = sol_orig + sol_core
    if cut_mm > 0:
        cut_z = float(bmin[2]) + cut_mm
        united = united.trim_by_plane((0.0, 0.0, 1.0), cut_z)
        united = united.translate((0.0, 0.0, -cut_z))
    out = _as_mesh(united)
    out, removed_voids = _strip_internal_voids(out, drop_micro_specks=True)
    obmin, obmax = out.bounds
    out.apply_translation([
        -0.5 * float(obmin[0] + obmax[0]),
        -0.5 * float(obmin[1] + obmax[1]),
        -float(obmin[2]),
    ])
    if float(out.extents[2]) > 0:
        out.apply_scale(target_h / float(out.extents[2]))
    info = {
        "solidified": True,
        "input_volume_mm3": round(input_vol, 2) if input_vol is not None else None,
        "core_volume_mm3": round(float(sol_core.volume()), 2),
        "leveled_deg": leveled_deg,
        "removed_internal_voids": removed_voids,
    }
    return out, info


def _reseat_flat_base(mesh: trimesh.Trimesh, target_h: float, trim_mm: float = 0.08) -> trimesh.Trimesh:
    """Restore a razor-flat Z=0 bed plane and exact height after QEM edge collapses."""
    import manifold3d as md

    sol = md.Manifold(md.Mesh(
        vert_properties=np.ascontiguousarray(mesh.vertices, dtype=np.float32),
        tri_verts=np.ascontiguousarray(mesh.faces, dtype=np.uint32),
    ))
    if sol.status() != md.Error.NoError or sol.is_empty():
        sol = _solid(mesh)
    z0 = float(mesh.bounds[0, 2]) + trim_mm
    sol = sol.trim_by_plane((0.0, 0.0, 1.0), z0).translate((0.0, 0.0, -z0))
    out = _as_mesh(sol)
    bmin, bmax = out.bounds
    out.apply_translation([-0.5 * float(bmin[0] + bmax[0]), -0.5 * float(bmin[1] + bmax[1]), -float(bmin[2])])
    if float(out.extents[2]) > 0:
        out.apply_scale(target_h / float(out.extents[2]))
    return out


def process_photo(source: Path, output: Path, *, height_mm: float, cut_mm: float,
                  keep_parts: bool, solidify: bool = False, level_tilt: bool = False,
                  target_faces: int | None = None, qem_bin: Path | None = None) -> dict:
    """Normalize arbitrary generator scale and cap the model at the bed."""
    try:
        mesh, changes = _edit(load_mesh(source), largest=not keep_parts, repair=True,
                              height_mm=height_mm, cut_mm=cut_mm)
        mesh.apply_translation([0, 0, -mesh.bounds[0, 2]])
        if solidify:
            mesh, solid_info = solidify_hollow(mesh, cut_mm=min(cut_mm, 0.4),
                                               level_tilt=level_tilt, height_mm=height_mm)
            changes.update(solid_info)
        if target_faces is not None and len(mesh.faces) > target_faces:
            from u1tools import trellis

            mesh = trellis.decimate_qem_obj(mesh, qem_bin, target_faces)
            mesh = _reseat_flat_base(mesh, height_mm)
            if solidify:
                mesh, qem_voids = _strip_internal_voids(mesh, drop_micro_specks=True)
                changes["removed_internal_voids"] = int(changes.get("removed_internal_voids", 0)) + qem_voids
            changes["decimated_target_faces"] = target_faces
        return {**_export(mesh, output, source), **changes}
    except Exception as exc:
        raise ValueError(f"Photo mesh processing failed: {exc}") from exc


def split_bodies(mesh: trimesh.Trimesh, source: Path, directory: Path, profile: PrinterProfile,
                 assignments: str | None = None) -> dict:
    bodies = _bodies(mesh, repair=False)
    pos_vols = [float(b.volume) for b in bodies if b.is_watertight and b.volume > 0]
    dropped_voids = 0
    if pos_vols:
        max_pos = max(pos_vols)
        filtered = []
        for body in bodies:
            if body.is_watertight and body.volume <= 0 and abs(float(body.volume)) < max_pos * 1e-4:
                dropped_voids += 1
                continue
            filtered.append(body)
        if filtered:
            bodies = filtered
    tools = ([tool.strip().upper() for tool in assignments.split(",")]
             if assignments is not None else ["T0"] * len(bodies))
    if len(tools) != len(bodies) or any(t not in profile.valid_tools() for t in tools):
        raise ValueError(f"Assign one tool per body ({len(bodies)}), in inspect order. "
                         f"Available on {profile.name}: {', '.join(profile.valid_tools())}")
    paths = [directory / f"body_{i + 1:02d}.stl" for i in range(len(bodies))]
    toolmap = directory / "toolmap.json"
    if any(p.exists() or p.is_symlink() for p in [toolmap, *paths]):
        raise ValueError("Split output already exists. Choose a new directory.")
    solids = [_solid(body) for body in bodies]
    overlaps = []
    for i, body in enumerate(bodies):
        for j in range(i):
            low = np.maximum(body.bounds[0], bodies[j].bounds[0])
            high = np.minimum(body.bounds[1], bodies[j].bounds[1])
            if np.all(high > low) and (solids[i] ^ solids[j]).volume() > 1e-6:
                overlaps.append([j + 1, i + 1])
    objects = []
    for path, body, tool in zip(paths, bodies, tools):
        _export(body, path, source)
        objects.append({"path": path.name, "name": path.stem, "tool": tool,
                        "touchscreen": profile.tool_info(tool)["display"]})
    toolmap.write_text(json.dumps({"title": source.stem, "objects": objects}, indent=2),
                       encoding="utf-8")
    result = {"ok": True, "tool": "u1-mesh", "toolmap": str(toolmap), "objects": objects,
              "overlapping_bodies": overlaps, "hint": (
                  "Resolve overlapping bodies with mesh boolean difference before handoff."
                  if overlaps else "Preview and check DfAM before handoff.")}
    if dropped_voids:
        result["dropped_negative_shells"] = dropped_voids
    return result


def _voxel(mesh: trimesh.Trimesh, pitch: float) -> trimesh.Trimesh:
    _positive(pitch, "pitch-mm")
    # Marching cubes materializes a dense volume. Refuse impractical allocations.
    shape = [math.ceil(float(d) / pitch) + 3 for d in mesh.extents]
    if math.prod(shape) > 16_000_000 or max(shape) > 2048:
        raise ValueError("Voxel grid too large. Increase --pitch-mm or split the model.")
    # A thin model can have a tiny dense grid yet require millions of triangles
    # during trimesh's recursive edge bisection. Bound that stage independently.
    budget = 4_000_000
    for first in range(0, len(mesh.faces), 65536):
        triangles = mesh.vertices[mesh.faces[first:first + 65536]]
        edges = np.linalg.norm(triangles - np.roll(triangles, 1, axis=1), axis=2)
        depth = np.ceil(np.log2(np.maximum(1.0, edges.max(axis=1) * 2 / pitch)))
        budget -= int(np.exp2(2 * depth).sum())
        if budget < 0 or depth.max() > 10:
            raise ValueError("Voxel subdivision too large. Increase --pitch-mm or split the model.")
    try:
        import skimage.measure  # noqa: F401
    except ImportError as exc:
        raise ValueError("Voxelization requires u1 setup-pack mesh-edit") from exc
    grid = mesh.voxelized(pitch).fill()
    return grid.marching_cubes.apply_transform(grid.transform)


def run(args: argparse.Namespace) -> dict:
    mesh = load_mesh(args.source)
    if args.action == "inspect":
        bodies = _bodies(mesh, repair=False)
        return {"ok": True, "tool": "u1-mesh", "src": str(args.source), **_summary(mesh),
                "bodies": [_summary(body) for body in bodies]}
    if args.action == "split":
        if args.profile and not args.profile.is_file():
            raise ValueError(f"Missing printer profile: {args.profile}")
        profile, _, _ = load_profile(explicit_path=args.profile)
        return split_bodies(mesh, args.source, args.dir, profile, args.tools)
    if args.action == "voxel":
        return {**_export(_voxel(mesh, args.pitch_mm), args.out, args.source),
                "warning": "Resampling can fill cavities, fuse details and change dimensions. Check DfAM."}
    if args.action == "solidify":
        solid_mesh, info = solidify_hollow(
            mesh, grid_n=args.grid_n, erode_mm=args.erode_mm, cut_mm=args.cut_mm,
            level_tilt=args.level_tilt, height_mm=args.height_mm,
        )
        if args.target_faces is not None and len(solid_mesh.faces) > args.target_faces:
            from u1tools import trellis

            qem_bin = trellis.post_replay_binary(trellis.binary(repo_root() / ".venv-ai3d"))
            target_h = float(args.height_mm) if args.height_mm is not None else float(solid_mesh.extents[2])
            solid_mesh = trellis.decimate_qem_obj(solid_mesh, qem_bin, args.target_faces)
            solid_mesh = _reseat_flat_base(solid_mesh, target_h)
            solid_mesh, qem_voids = _strip_internal_voids(solid_mesh, drop_micro_specks=True)
            info["removed_internal_voids"] = int(info.get("removed_internal_voids", 0)) + qem_voids
            info["decimated_target_faces"] = args.target_faces
        return {**_export(solid_mesh, args.out, args.source), **info}
    if args.action == "boolean":
        left, right = _solid(mesh), _solid(load_mesh(args.other))
        if args.op == "union":
            result = left + right
        elif args.op == "difference":
            result = left - right
        else:
            result = left ^ right
        return _export(_as_mesh(result), args.out, args.source, args.other)
    if args.action == "cut":
        _positive(args.cut_mm, "cut-mm")
    mesh, changes = _edit(mesh, repair=args.action == "repair", largest=args.largest,
                          cut_mm=args.cut_mm, height_mm=args.height_mm, max_mm=args.max_mm)
    return {**_export(mesh, args.out, args.source), **changes}


def register(subparsers) -> None:
    for action in ("inspect", "repair", "scale", "cut", "voxel", "solidify", "boolean", "split"):
        cmd = subparsers.add_parser(action)
        cmd.add_argument("source", type=Path)
        cmd.set_defaults(largest=False, cut_mm=0.0, height_mm=None, max_mm=None)
        if action not in {"inspect", "split"}:
            cmd.add_argument("-o", "--out", type=Path, required=True, help="output STL")
        if action in {"repair", "scale"}:
            group = cmd.add_mutually_exclusive_group(required=action == "scale")
            group.add_argument("--height-mm", type=float)
            group.add_argument("--max-mm", type=float, help="target longest dimension")
        if action in {"repair", "cut"}:
            cmd.add_argument("--cut-mm", type=float, required=action == "cut",
                             help="remove from bottom and cap at Z=0")
        if action == "repair":
            cmd.add_argument("--largest", action="store_true", help="discard all but the largest body")
        elif action == "voxel":
            cmd.add_argument("--pitch-mm", type=float, required=True, help="voxel size in mm")
        elif action == "solidify":
            cmd.add_argument("--height-mm", type=float, help="optional final height in mm")
            cmd.add_argument("--cut-mm", type=float, default=0.4, help="flat bottom trim at Z=0 (default 0.4 mm)")
            cmd.add_argument("--erode-mm", type=float, default=2.6, help="inward core offset from exterior skin")
            cmd.add_argument("--grid-n", type=int, default=260, help="interior voxel grid resolution")
            cmd.add_argument("--level-tilt", action="store_true", help="level a slightly tilted base flush to Z=0")
            cmd.add_argument("--target-faces", type=int, help="optional post-replay GPU/C++ QEM face target")
        elif action == "boolean":
            cmd.add_argument("other", type=Path)
            cmd.add_argument("--op", choices=("union", "difference", "intersection"), required=True)
        elif action == "split":
            cmd.add_argument("-d", "--dir", type=Path, required=True)
            cmd.add_argument("--tools", help="comma-separated tools in inspect order, default all T0")
            cmd.add_argument("--profile", type=Path)


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    parser = argparse.ArgumentParser(prog="u1 mesh")
    register(parser.add_subparsers(dest="action", required=True))
    args = parser.parse_args(argv)
    try:
        return emit(run(args))
    except Exception as exc:
        return emit({"ok": False, "tool": "u1-mesh", "error": str(exc)})
