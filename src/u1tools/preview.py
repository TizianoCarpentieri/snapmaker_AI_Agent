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
}


def _scad_for(src: Path) -> tuple[Path, Path | None]:
    """Return a .scad path and an optional temp file to clean up."""
    if src.suffix.lower() == ".scad":
        return src, None
    if src.suffix.lower() in {".stl", ".off", ".amf", ".3mf"}:
        tmp = Path(tempfile.mkdtemp(prefix="u1-preview-")) / "import.scad"
        tmp.write_text(f'import("{src.as_posix()}");\n', encoding="utf-8")
        return tmp, tmp.parent
    raise ValueError(f"preview expects .scad/.stl/.3mf, got {src.suffix}")


def render_views(src: Path, out_dir: Path, views: list[str], size: str = "800,600") -> dict:
    binary = which_openscad()
    if binary is None:
        return {
            "ok": False,
            "tool": "u1-preview",
            "error": "OpenSCAD CLI not found. Run `python scripts/u1 doctor`.",
        }
    src = src.resolve()
    if not src.is_file():
        return {"ok": False, "tool": "u1-preview", "error": f"source not found: {src}"}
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
