from __future__ import annotations

import argparse
import subprocess
import tempfile
from pathlib import Path

from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root, which_openscad

# OpenSCAD --camera=tx,ty,tz,rotx,roty,rotz,dist  + --viewall --autocenter
VIEWS = {
    "iso": "0,0,0,55,0,25,0",
    "top": "0,0,0,0,0,0,0",
    "front": "0,0,0,90,0,0,0",
    "right": "0,0,0,90,0,90,0",
    "rear": "0,0,0,90,0,180,0",
    "left": "0,0,0,90,0,270,0",
    "bottom": "0,0,0,180,0,0,0",
}
EYES = {
    "iso": (1, -1, 1), "front": (0, -1, 0), "rear": (0, 1, 0),
    "right": (1, 0, 0), "left": (-1, 0, 0), "top": (0, 0, 1), "bottom": (0, 0, -1),
}


def _rasterize(canvas, triangles, rgb):
    """Orthographic z-buffer. Bound temporary storage even for dense or very large faces."""
    import numpy as np

    a = triangles[:, 0]
    b = triangles[:, 1] - a
    c = triangles[:, 2] - a
    det = b[:, 0] * c[:, 1] - b[:, 1] * c[:, 0]
    lower = np.ceil(triangles[:, :, :2].min(axis=1)).astype(np.int64)
    upper = np.floor(triangles[:, :, :2].max(axis=1)).astype(np.int64)
    widths, heights = (upper - lower + 1).T
    counts = np.where(np.abs(det) > 1e-10, widths * heights, 0)
    ends = np.cumsum(counts)
    if ends[-1] > 300_000_000:
        raise ValueError("projected triangles exceed preview budget, reduce --size or inspect individual bodies")
    # Each candidate pixel refers to one triangle. Keep depth in the high bits
    # so that maximum.at resolves overlaps independently of facet/part order.
    for start in range(0, int(ends[-1]), 150_000):
        indexes = np.arange(start, min(start + 150_000, ends[-1]))
        face = np.searchsorted(ends, indexes, side="right")
        offset = indexes + counts[face] - ends[face]
        x = lower[face, 0] + offset % widths[face]
        y = lower[face, 1] + offset // widths[face]
        dx, dy = x - a[face, 0], y - a[face, 1]
        u = (dx * c[face, 1] - dy * c[face, 0]) / det[face]
        v = (dy * b[face, 0] - dx * b[face, 1]) / det[face]
        inside = (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9)
        i = face[inside]
        depth = a[i, 2] + u[inside] * b[i, 2] + v[inside] * c[i, 2]
        score = (np.rint(depth).astype(np.uint64) << 24) | rgb[i]
        np.maximum.at(canvas, (y[inside], x[inside]), score)


def _render_mesh(bodies, view, width, height):
    import numpy as np
    from PIL import Image, ImageColor

    eye = np.array(EYES[view], dtype=float)
    eye /= np.linalg.norm(eye)
    up = (0, 0, 1) if abs(eye[2]) < 1 else (0, eye[2], 0)
    right = np.cross(up, eye)
    right /= np.linalg.norm(right)
    camera = np.column_stack((right, np.cross(eye, right), eye))
    vertices = [body.mesh.vertices @ camera for body in bodies]
    lo = np.min([v.min(axis=0) for v in vertices], axis=0)
    hi = np.max([v.max(axis=0) for v in vertices], axis=0)
    # Two samples per axis at the default output resolution.
    aa = 2 if width * height <= 1_000_000 else 1
    dims = np.array([width, height]) * aa
    scale = 0.9 * np.min(dims / np.maximum(hi[:2] - lo[:2], 1e-8))
    canvas = np.zeros(tuple(dims[::-1]), dtype=np.uint64)
    for body, points in zip(bodies, vertices):
        points[:, :2] = (points[:, :2] - (lo[:2] + hi[:2]) / 2) * [scale, -scale] + (dims - 1) / 2
        points[:, 2] = 1 + (points[:, 2] - lo[2]) * (2**32 / max(hi[2] - lo[2], 1e-8))
        normal = body.mesh.face_normals @ camera
        normal[normal[:, 2] < 0] *= -1
        key = np.maximum(normal @ [-0.48, 0.65, 0.59], 0)
        light = 0.3 + 0.32 * normal[:, 2] + 0.48 * key
        color = ImageColor.getrgb(body.color)[:3]
        shaded = np.clip(light[:, None] * color + 12 * key[:, None] ** 8, 0, 255).astype(np.uint64)
        rgb = (shaded[:, 0] << 16) | (shaded[:, 1] << 8) | shaded[:, 2]
        for start in range(0, len(rgb), 50_000):
            batch = slice(start, start + 50_000)
            _rasterize(canvas, points[body.mesh.faces[batch]], rgb[batch])
    if not canvas.any():
        raise ValueError("no visible surface in this view")
    canvas[canvas == 0] = 0xF5F6F7
    pixels = np.stack([canvas >> 16, canvas >> 8, canvas], axis=-1).astype(np.uint8)
    return Image.fromarray(pixels).resize((width, height), Image.Resampling.LANCZOS)


def _scad_for(src: Path) -> tuple[Path, Path | None]:
    """Return a .scad path and an optional temp file to clean up."""
    if src.suffix.lower() == ".scad":
        return src, None
    if src.suffix.lower() in {".off", ".amf"}:
        tmp = Path(tempfile.mkdtemp(prefix="u1-preview-")) / "import.scad"
        tmp.write_text(f'import("{src.as_posix()}");\n', encoding="utf-8")
        return tmp, tmp.parent
    raise ValueError(f"unsupported preview format: {src.suffix}")


def render_views(src: Path, out_dir: Path, views: list[str], size: str = "800,600") -> dict:
    src = src.resolve()
    if not src.is_file():
        return {"ok": False, "tool": "u1-preview", "error": f"source not found: {src}"}
    if src.suffix.lower() in {".stl", ".obj", ".3mf", ".json", ".glb"}:
        from u1tools.dfam import _load_bodies

        images = {}
        try:
            width, height = (int(value) for value in size.split(","))
            if min(width, height) < 16 or width * height > 4_000_000:
                raise ValueError("--size must be WIDTH,HEIGHT, at least 16 per side and at most 4 MP")
            if not views or any(view not in EYES for view in views):
                raise ValueError(f"expected views from {', '.join(EYES)}")
            bodies = _load_bodies(src)
            out_dir.mkdir(parents=True, exist_ok=True)
            for name in views:
                png = out_dir / f"{src.stem}_{name}.png"
                _render_mesh(bodies, name, width, height).save(png)
                images[name] = str(png)
        except Exception as exc:
            return {"ok": False, "tool": "u1-preview", "error": str(exc), "images": images}
        return {
            "ok": True, "tool": "u1-preview", "src": str(src), "renderer": "cpu",
            "images": images, "errors": [],
            "hint": "Compare silhouette and fine features with the reference. Check the underside and part alignment.",
        }
    binary = which_openscad()
    if binary is None:
        return {
            "ok": False,
            "tool": "u1-preview",
            "error": "OpenSCAD CLI not found. Run `python scripts/u1 doctor`.",
        }
    try:
        scad, tmpdir = _scad_for(src)
    except ValueError as e:
        return {"ok": False, "tool": "u1-preview", "error": str(e)}

    out_dir.mkdir(parents=True, exist_ok=True)
    images: dict[str, str] = {}
    errors: list[str] = []
    for name in views:
        cam = VIEWS.get(name)
        if cam is None:
            errors.append(f"unknown view {name}")
            continue
        png = out_dir / f"{src.stem}_{name}.png"
        cmd = [
            str(binary),
            "--imgsize=" + size,
            f"--camera={cam}",
            "--viewall",
            "--autocenter",
            "--projection=ortho",
            "--colorscheme=Cornfield",
            "-o",
            str(png),
            str(scad),
        ]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if p.returncode != 0 or not png.is_file():
            errors.append(f"{name}: {(p.stderr or p.stdout)[-1500:]}")
        else:
            images[name] = str(png)

    if tmpdir is not None:
        for child in Path(tmpdir).glob("*"):
            child.unlink(missing_ok=True)
        Path(tmpdir).rmdir()

    ok = bool(images) and not errors
    return {
        "ok": ok,
        "tool": "u1-preview",
        "src": str(src),
        "images": images,
        "errors": errors,
        "hint": (
            "Read the PNGs with vision. Check proportions, missing booleans, "
            "orientation (largest face down), and obvious collisions. "
            "Do not load all views if one isometric answers the question."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    p = argparse.ArgumentParser(prog="u1 preview")
    p.add_argument("src", type=Path)
    p.add_argument("-d", "--out-dir", type=Path, default=None)
    p.add_argument("--views", default="iso,top,front,right")
    p.add_argument("--size", default="800,600")
    args = p.parse_args(argv)
    out_dir = args.out_dir or (args.src.resolve().parent / "preview")
    views = [v.strip() for v in args.views.split(",") if v.strip()]
    return emit(render_views(args.src.resolve(), out_dir, views, args.size))
