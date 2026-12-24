"""Check true orientation of S4b ROI head, export clean compact boards (09 & 10) into docs/risultati_rnd/,
and verify real Snapmaker Orca 2.4.2 slicing + check-gcode on S2."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
import trimesh

from u1tools.eval3d import make_look_at_camera, render_pinhole
from u1tools.mesh import load_mesh
from vlm3d_lab.benchmark import REPO_ROOT, normalize_mesh_to_150mm, run_u1_json

SWING_OUT = REPO_ROOT / "models" / "local_tuning_rnd" / "swing_runs"
DOCS_IMG = REPO_ROOT / "docs" / "risultati_rnd"
ROI_IMG = Path(r"D:\u1_ai3d_cache\tmp\test_swing\p2_experiments\front_head_crop.png")


def render_s4b_cardinals(glb_path: Path, out_dir: Path) -> None:
    """Render all 6 cardinal directions of S4b (decimated slightly or raw) to see its true face."""
    out_dir.mkdir(parents=True, exist_ok=True)
    m = load_mesh(glb_path)
    # Center & scale to 100 mm max extent (keep raw orientation so we see every axis clearly!)
    bmin, bmax = m.bounds
    c = 0.5 * (bmin + bmax)
    s = 100.0 / max(float(np.max(bmax - bmin)), 1e-6)
    v = (np.asarray(m.vertices, dtype=np.float64) - c) * s
    m = trimesh.Trimesh(v, m.faces, process=False)
    bmin, bmax = m.bounds
    center = 0.5 * (bmin + bmax)
    dist = 190.0
    sz = 420
    # In glTF Y-up: front is +Z (eye at +Z, up +Y); if rotated, one of the 6 cardinals shows the face upright!
    specs = [
        ("posZ_upY", center + np.array([0, 0, dist]), (0, 1, 0)),
        ("negZ_upY", center + np.array([0, 0, -dist]), (0, 1, 0)),
        ("posY_upZ", center + np.array([0, dist, 0]), (0, 0, 1)),
        ("negY_upZ", center + np.array([0, -dist, 0]), (0, 0, 1)),
        ("posX_upY", center + np.array([dist, 0, 0]), (0, 1, 0)),
        ("negX_upY", center + np.array([-dist, 0, 0]), (0, 1, 0)),
    ]
    tiles = []
    for name, eye, up in specs:
        cam = make_look_at_camera(name, eye, center, width=sz, height=sz, hfov_deg=34.0, up=up, near=5.0)
        rr = render_pinhole(m, cam, base_color=(196, 200, 206))
        im = Image.fromarray(rr.rgb)
        ImageDraw.Draw(im).rectangle([0, 0, 180, 22], fill=(245, 245, 245))
        ImageDraw.Draw(im).text((6, 4), f"S4b · {name}", fill=(15, 15, 15))
        im.save(out_dir / f"{name}.png")
        tiles.append(im)
    strip = Image.new("RGB", (sz * len(tiles), sz), (242, 242, 242))
    for i, im in enumerate(tiles):
        strip.paste(im, (i * sz, 0))
    strip.save(out_dir / "s4b_cardinals.jpg", quality=90)


def main() -> None:
    DOCS_IMG.mkdir(parents=True, exist_ok=True)
    # 1. Inspect S4b true orientation across all 6 cardinals
    s4b_glb = SWING_OUT / "S4_roi_head_hands" / "s4b_pixal_roi_1536.glb"
    render_s4b_cardinals(s4b_glb, SWING_OUT / "S4_roi_head_hands" / "cardinals_s4b")

    # 2. Export compact 09_swing_tuning_5way.jpg
    b5 = Image.open(SWING_OUT / "BOARD_SWING_TUNING_5WAY.jpg").convert("RGB")
    b5.save(DOCS_IMG / "09_swing_tuning_5way.jpg", quality=88, optimize=True)

    # 3. Slice S2_150mm.stl in Snapmaker Orca 2.4.2 + check-gcode
    s2_stl = SWING_OUT / "S2_p1p2_cfg30_s18" / "eval" / "S2_p1p2_cfg30_s18_150mm_aligned.stl"
    s2_slice_dir = SWING_OUT / "S2_p1p2_cfg30_s18" / "slice_orca"
    s2_slice_dir.mkdir(parents=True, exist_ok=True)
    sl = run_u1_json(["slice", str(s2_stl), "-d", str(s2_slice_dir)], timeout=600)
    gc = None
    if sl.get("ok") and sl.get("gcode"):
        gc = run_u1_json(["check-gcode", sl["gcode"]], timeout=120)
    summary_p = SWING_OUT / "swing_tuning_summary.json"
    summary = json.loads(summary_p.read_text(encoding="utf-8"))
    summary["S2_p1p2_cfg30_s18"]["slice_orca"] = {
        "ok": sl.get("ok"),
        "estimated_time_str": sl.get("estimated_time_str"),
        "filament_used_g": sl.get("filament_used_g"),
        "gcode_ok": (gc or {}).get("ok"),
        "extrusion_bbox": (gc or {}).get("extrusion_bbox"),
        "issues": (gc or {}).get("issues"),
    }
    summary_p.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary["S2_p1p2_cfg30_s18"]["slice_orca"], indent=2))


if __name__ == "__main__":
    main()
