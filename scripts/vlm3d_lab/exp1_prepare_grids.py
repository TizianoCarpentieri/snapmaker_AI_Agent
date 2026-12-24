"""Prepare calibrated VLM coordinate-grid boards for:
  1. Quantitative synthetic ground-truth accuracy test (hidden GT landmarks vs VLM-read 3D).
  2. Real swing benchmark: full-body & 4x zoomed face/profile grids + side-by-side comparison grids.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import trimesh

from u1tools.eval3d import project_points, render_pinhole
from vlm3d_lab.benchmark import (
    BENCHMARK_DIR,
    SWING_VIEWS_DIR,
    build_mm_cameras,
    load_input_masks,
)
from vlm3d_lab.vlm_grid import make_grid_crop, make_side_by_side_grid_board, save_json


def prepare_synthetic_gt_test(out_dir: Path) -> dict[str, Any]:
    """Build a multi-feature 3D calibration object with 8 sharp, unambiguous hidden GT landmarks."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cams = build_mm_cameras(target_height_mm=150.0)

    # Composite geometric statue: chamfered base + vertical column + asymmetric visor/nose cone + ear pin + top crescent block
    parts: list[trimesh.Trimesh] = []
    # 1. Base box: X in [-28, 28], Y in [-38, 38], Z in [0, 12]
    base = trimesh.creation.box(extents=[56.0, 76.0, 12.0])
    base.apply_translation([0.0, 0.0, 6.0])
    parts.append(base)
    # 2. Torso cylinder + head sphere at (0, 6, 102) radius 14
    body = trimesh.creation.cylinder(radius=12.0, height=78.0, sections=48)
    body.apply_translation([0.0, 6.0, 51.0])
    parts.append(body)
    head = trimesh.creation.icosphere(subdivisions=4, radius=14.0)
    head.apply_translation([0.0, 6.0, 102.0])
    parts.append(head)
    # 3. Sharp nose pyramid protruding along -Y at (0, -8 - 6, 100)
    nose = trimesh.creation.cone(radius=3.5, height=7.0, sections=24)
    # Default cone base at Z=0, apex at Z=height -> rotate -90 deg around X so apex points to -Y?
    # rot_x(+90 deg): (0,0,1) -> (0,-1,0)
    nose.apply_transform(trimesh.transformations.rotation_matrix(math.radians(90.0), [1, 0, 0]))
    nose.apply_translation([0.0, -7.0, 100.5])
    parts.append(nose)
    # 4. Left & right eye studs on front face (-Y)
    for sx in (-5.5, 5.5):
        stud = trimesh.creation.icosphere(subdivisions=3, radius=1.8)
        stud.apply_translation([sx, -6.8, 105.0])
        parts.append(stud)
    # 5. Asymmetric earring sphere on subject's left (+X side -> right side of front view!)
    earring = trimesh.creation.icosphere(subdivisions=3, radius=2.2)
    earring.apply_translation([15.2, 6.0, 95.5])
    parts.append(earring)
    # 6. Top spire reaching Z=150 at (0, -25, 146)
    spire = trimesh.creation.cone(radius=6.0, height=28.0, sections=32)
    spire.apply_translation([0.0, -24.0, 122.0])
    parts.append(spire)

    mesh = trimesh.util.concatenate(parts)

    # Exact hidden ground-truth 3D landmarks (visible in front and/or left)
    gt_landmarks_3d = {
        "gt_base_front_left_top": [-28.0, -38.0, 12.0],
        "gt_base_front_right_top": [28.0, -38.0, 12.0],
        "gt_base_rear_left_top": [-28.0, 38.0, 12.0],
        "gt_nose_apex": [0.0, -14.0, 100.5],
        "gt_eye_l_front": [-5.5, -8.6, 105.0],
        "gt_eye_r_front": [5.5, -8.6, 105.0],
        "gt_earring_center": [15.2, 6.0, 95.5],
        "gt_spire_apex": [0.0, -24.0, 150.0],
    }

    gt_2d: dict[str, dict[str, list[float]]] = {}
    for vid in ("front", "left", "right"):
        cam = cams[vid]
        r = render_pinhole(mesh, cam, base_color=(188, 195, 205), cull_backface=False)
        raw_p = out_dir / f"synth_{vid}.png"
        from PIL import Image
        Image.fromarray(r.rgb).save(raw_p)
        # Full grid (50px major, 10px minor)
        make_grid_crop(raw_p, out_dir / f"synth_{vid}_full_grid.png",
                       crop_box=(180, 40, 894, 1060), upscale=1, major_step_px=50, minor_step_px=10,
                       title=f"SYNTH {vid.upper()} FULL")
        # Head zoom grid (20px major, 5px minor)
        if vid == "front":
            box = (420, 260, 654, 480)
        elif vid == "left":
            box = (360, 260, 620, 480)
        else:
            box = (454, 260, 714, 480)
        make_grid_crop(raw_p, out_dir / f"synth_{vid}_head_grid.png",
                       crop_box=box, upscale=3, major_step_px=20, minor_step_px=5,
                       title=f"SYNTH {vid.upper()} HEAD ZOOM")
        # Record hidden exact projections
        for name, xyz in gt_landmarks_3d.items():
            uv, _, _ = project_points(np.array([xyz], dtype=np.float64), cam)
            gt_2d.setdefault(name, {})[vid] = [round(float(uv[0, 0]), 3), round(float(uv[0, 1]), 3)]

    meta = {"gt_landmarks_3d": gt_landmarks_3d, "gt_landmarks_2d": gt_2d}
    save_json(meta, out_dir / "hidden_gt.json")
    return meta


def prepare_swing_grids(out_dir: Path) -> dict[str, Any]:
    """Prepare calibrated full-body and 4x zoomed face/profile/detail grids for the swing case."""
    out_dir.mkdir(parents=True, exist_ok=True)
    masks = load_input_masks(SWING_VIEWS_DIR)

    # Compute exact foreground bbox on front and left to frame crops cleanly
    info: dict[str, Any] = {}
    for vid in ("front", "left", "right", "back"):
        rgb, m = masks[vid]
        ys, xs = np.where(m)
        info[vid] = {"bbox": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]}
        # Full view grid (50px major, 10px minor)
        x0 = max(0, int(xs.min()) - 40)
        y0 = max(0, int(ys.min()) - 30)
        x1 = min(1074, int(xs.max()) + 40)
        y1 = min(1074, int(ys.max()) + 30)
        make_grid_crop(
            rgb, out_dir / f"input_{vid}_full_grid.png",
            crop_box=(x0, y0, x1, y1), upscale=1, major_step_px=50, minor_step_px=10,
            title=f"INPUT {vid.upper()} FULL",
        )

    # Zoomed face + neckline + hands grids on front and left (precise pixel ticks!)
    # In front.png (1074x1074): head/face + upper torso sits around u:[440..640], v:[330..530]
    face_front_box = (440, 330, 640, 530)
    make_grid_crop(
        masks["front"][0], out_dir / "input_front_face_grid.png",
        crop_box=face_front_box, upscale=4, major_step_px=20, minor_step_px=5,
        title="INPUT FRONT FACE+NECKLINE (4x)",
    )
    # In left.png (1074x1074): head/face profile sits on the left side (check bbox!)
    lx0, ly0, lx1, ly1 = info["left"]["bbox"]
    # Head in left view is around top-left of person: u:[290..490], v:[330..520]
    face_left_box = (270, 330, 480, 520)
    make_grid_crop(
        masks["left"][0], out_dir / "input_left_face_grid.png",
        crop_box=face_left_box, upscale=4, major_step_px=20, minor_step_px=5,
        title="INPUT LEFT PROFILE FACE (4x)",
    )
    # In right.png: head is mirrored horizontally around 537 -> u:[590..800], v:[330..520]
    face_right_box = (590, 330, 800, 520)
    make_grid_crop(
        masks["right"][0], out_dir / "input_right_face_grid.png",
        crop_box=face_right_box, upscale=4, major_step_px=20, minor_step_px=5,
        title="INPUT RIGHT PROFILE FACE (4x)",
    )

    # Side-by-side comparison grids against baselines (if already rendered!)
    for bname, bdir in (
        ("rodin", BENCHMARK_DIR / "eval_baseline_rodin" / "renders"),
        ("p1p2", BENCHMARK_DIR / "eval_baseline_p1p2" / "renders"),
    ):
        tf = bdir / "turn_front.png"
        tl = bdir / "turn_left.png"
        if tf.is_file():
            make_side_by_side_grid_board(
                masks["front"][0], tf, out_dir / f"compare_face_front_input_vs_{bname}.png",
                crop_box=face_front_box, left_title="INPUT FRONT", right_title=f"{bname.upper()} FRONT",
                upscale=4, major_step_px=20, minor_step_px=5,
            )
        if tl.is_file():
            make_side_by_side_grid_board(
                masks["left"][0], tl, out_dir / f"compare_face_left_input_vs_{bname}.png",
                crop_box=face_left_box, left_title="INPUT LEFT", right_title=f"{bname.upper()} LEFT",
                upscale=4, major_step_px=20, minor_step_px=5,
            )

    save_json(info, out_dir / "swing_grid_info.json")
    return info


if __name__ == "__main__":
    prepare_synthetic_gt_test(BENCHMARK_DIR / "exp1_synth_gt")
    prepare_swing_grids(BENCHMARK_DIR / "exp1_swing_grids")
    print(json.dumps({"ok": True, "synth": str(BENCHMARK_DIR / "exp1_synth_gt"), "swing": str(BENCHMARK_DIR / "exp1_swing_grids")}, indent=2))
