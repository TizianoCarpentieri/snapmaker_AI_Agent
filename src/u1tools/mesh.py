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
                        and np.all(shell.bounds[0] > outer.bounds[0])
                        and np.all(shell.bounds[1] < outer.bounds[1])
                        and outer.contains(shell.vertices[:1])[0]):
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
    v[dup] -= fixed.vertex_normals[dup] * (max_ext * 1e-4)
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


def process_photo(source: Path, output: Path, *, height_mm: float, cut_mm: float,
                  keep_parts: bool) -> dict:
    """Normalize arbitrary generator scale and cap the model at the bed."""
    try:
        mesh, changes = _edit(load_mesh(source), largest=not keep_parts, repair=True,
                              height_mm=height_mm, cut_mm=cut_mm)
        mesh.apply_translation([0, 0, -mesh.bounds[0, 2]])
        return {**_export(mesh, output, source), **changes}
    except Exception as exc:
        raise ValueError(f"Photo mesh processing failed: {exc}") from exc


def split_bodies(mesh: trimesh.Trimesh, source: Path, directory: Path, profile: PrinterProfile,
                 assignments: str | None = None) -> dict:
    bodies = _bodies(mesh, repair=False)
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
    return {"ok": True, "tool": "u1-mesh", "toolmap": str(toolmap), "objects": objects,
            "overlapping_bodies": overlaps, "hint": (
                "Resolve overlapping bodies with mesh boolean difference before handoff."
                if overlaps else "Preview and check DfAM before handoff.")}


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
    for action in ("inspect", "repair", "scale", "cut", "voxel", "boolean", "split"):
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
