"""GPU parameter-tuning & ablation suite for test_swing (girl on crescent moon swing) on RTX 3090:
  Directly tests whether parameter tuning + VLM surgical hand masking + high-res ROI head/hands crop
  resolve the two observed local gaps (flat/flared head & mangled hands on rope):
    - S1: Pixal3D MV 1536 with VLM v4 hands+legs+back confidence masks + high steps (24) & calmer CFG (5.5)
    - S2: P1(S1) -> P2 Direct3D-V3 1536 --coarse-mesh with gentle CFG=3.0, steps=22 + fuse-p2
    - S3: PURE Direct3D-V3 1536 (NO coarse mesh!) at CFG=3.2, steps=20 on full front.png
          (scientific ablation isolating whether flared head / hand spike came from coarse P1 or Direct3D!)
    - S4a: ROI Head+Hands 1:1 crop (front_head_crop.png) -> Direct3D-V3 1536 (cfg=3.2, steps=20)
    - S4b: ROI Head+Hands 1:1 crop (front_head_crop.png) -> Pixal3D 1536 (--fov 12 --steps 24)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw
import trimesh

from u1tools import trellis
from u1tools.eval3d import make_look_at_camera, render_pinhole
from u1tools.mesh import load_mesh
from u1tools.pixal3d_mv import run_worker
from vlm3d_lab.benchmark import (
    BENCHMARK_DIR,
    REPO_ROOT,
    build_mm_cameras,
    evaluate_candidate_full,
    load_input_masks,
    normalize_mesh_to_150mm,
    run_u1_json,
)
from vlm3d_lab.geom_ops import flatten_base_at_z

OUT_ROOT = REPO_ROOT / "models" / "local_tuning_rnd"
SWING_IN = OUT_ROOT / "swing_inputs"
SWING_OUT = OUT_ROOT / "swing_runs"
SWING_CACHE = Path(r"D:\u1_ai3d_cache\tmp\test_swing")


def _run_trellis_cli(args: list[str], cwd: Path, timeout: int = 3600) -> float:
    env_ai3d = REPO_ROOT / ".venv-ai3d"
    exe = trellis.binary(env_ai3d)
    assert exe is not None and exe.is_file(), "trellis-cli.exe not found"
    cmd = [str(exe), *args, "--models", str(trellis.weights_dir(env_ai3d))]
    child_env = trellis.runtime_env({
        k: v for k, v in os.environ.items()
        if k.upper() not in {"PRINTER_API_KEY", "SNAPMAKER_U1_API_KEY", "FAL_KEY", "PYTHONPATH"}
    })
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, cwd=cwd, env=child_env, stdout=sys.stderr, stderr=sys.stderr, timeout=timeout)
    dt = round(time.perf_counter() - t0, 2)
    if proc.returncode != 0:
        raise RuntimeError(f"trellis-cli failed (rc={proc.returncode}): {' '.join(cmd)}")
    return dt


def _render_roi_board(mesh_path: Path, out_dir: Path, label: str, *, y_up_glb: bool = True) -> dict[str, Any]:
    """Render 4 angles (front, 3/4 left, left profile, 3/4 right) of an ROI head+hands sculpture."""
    out_dir.mkdir(parents=True, exist_ok=True)
    m = load_mesh(mesh_path)
    if y_up_glb:
        # glTF Y-up -> Z-up: (x, y, z) -> (x, -z, y)
        v = np.asarray(m.vertices, dtype=np.float64)
        m = trimesh.Trimesh(vertices=np.column_stack([v[:, 0], -v[:, 2], v[:, 1]]), faces=m.faces, process=False)
        trimesh.repair.fix_normals(m)
    m = normalize_mesh_to_150mm(m, target_height_mm=100.0)
    bmin, bmax = m.bounds
    center = 0.5 * (bmin + bmax)
    diag = float(np.linalg.norm(bmax - bmin))
    dist = diag * 1.45
    sz = 480
    views = [
        ("front",   center + np.array([0.0, -1.0, 0.0]) * dist),
        ("34_left", center + np.array([-0.55, -0.82, 0.15]) * dist),
        ("left",    center + np.array([-1.0, 0.0, 0.0]) * dist),
        ("34_right", center + np.array([0.55, -0.82, 0.15]) * dist),
    ]
    tiles = []
    for vn, eye in views:
        cam = make_look_at_camera(vn, eye, center, width=sz, height=sz, hfov_deg=32.0, near=5.0)
        rr = render_pinhole(m, cam, base_color=(196, 200, 206))
        im = Image.fromarray(rr.rgb)
        ImageDraw.Draw(im).text((8, 8), f"{label} · {vn}", fill=(20, 20, 20))
        im.save(out_dir / f"{vn}.png")
        tiles.append(im)
    strip = Image.new("RGB", (sz * len(tiles), sz), (242, 242, 242))
    for i, im in enumerate(tiles):
        strip.paste(im, (i * sz, 0))
    strip.save(out_dir / "roi_strip.jpg", quality=92)
    return {"tris": int(len(m.faces)), "watertight": bool(m.is_watertight)}


def _build_swing_transforms_v4(out_dir: Path) -> Path:
    """Copy existing transforms.json from Run 3 and inject our VLM v4 hands+legs+back confidence masks."""
    src_tr = SWING_CACHE / "runs" / "run3_4views_regional_mask_1536" / "mv_work" / "square" / "transforms.json"
    if not src_tr.is_file():
        raise FileNotFoundError(f"Expected Run 3 transforms.json at {src_tr}")
    data = json.loads(src_tr.read_text(encoding="utf-8"))
    v4_map = json.loads((SWING_IN / "swing_masks_meta.json").read_text(encoding="utf-8"))
    # Map view_00_front, view_01_right, view_02_back, view_03_left -> v4 confidence masks
    order = ["front", "right", "back", "left"]
    for idx, fr in enumerate(data.get("frames") or []):
        if idx < len(order):
            vid = order[idx]
            fr["confidence_mask_path"] = str(Path(v4_map[vid]).resolve())
            # Ensure file_path is absolute
            fp = Path(fr["file_path"])
            if not fp.is_absolute():
                fr["file_path"] = str((src_tr.parent / fp).resolve())
    out_dir.mkdir(parents=True, exist_ok=True)
    dst_tr = out_dir / "transforms_v4.json"
    dst_tr.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return dst_tr


def main() -> None:
    SWING_OUT.mkdir(parents=True, exist_ok=True)
    cams = build_mm_cameras(150.0)
    masks = load_input_masks()
    report: dict[str, Any] = {}

    # --- S1: Pixal3D MV 1536 with VLM v4 hands masks + high steps (24) & calmer CFG (5.5) ---
    s1_dir = SWING_OUT / "S1_p1_handsmask_s24_cfg55"
    tr_v4 = _build_swing_transforms_v4(s1_dir)
    s1_glb = s1_dir / "mv_base_s1.glb"
    s1_world_stl = s1_dir / "s1_world.stl"
    print("[1/4] Running S1: Pixal3D MV 1536 (v4 hands mask, ss=24/6.0, shape=24/5.5)...", flush=True)
    t0 = time.perf_counter()
    s1_worker = run_worker(REPO_ROOT, [
        "reconstruct",
        "--transforms", str(tr_v4),
        "--output", str(s1_glb),
        "--output-world-stl", str(s1_world_stl),
        "--resolution", "1536",
        "--seed", "42",
        "--ss-steps", "24", "--ss-cfg", "6.0",
        "--shape-steps", "24", "--shape-cfg", "5.5",
        "--remesh-band", "1.0",
        "--decimation-target", "1000000",
    ], timeout=1200)
    s1_dt = round(time.perf_counter() - t0, 2)
    s1_stl = s1_dir / "S1_150mm.stl"
    flatten_base_at_z(normalize_mesh_to_150mm(load_mesh(s1_world_stl), target_height_mm=150.0), cut_z_mm=0.20).export(s1_stl)
    s1_eval = evaluate_candidate_full(s1_stl, "S1_p1_handsmask_s24", s1_dir / "eval", cameras_mm=cams, input_masks=masks, run_slice=False)
    report["S1_p1_handsmask_s24"] = {"elapsed_s": s1_dt, "worker": s1_worker.get("metrics"), "eval": s1_eval}

    # --- S2: P1(S1) -> P2 Direct3D-V3 1536 --coarse-mesh with gentle CFG=3.0, steps=18 + fuse-p2 ---
    s2_dir = SWING_OUT / "S2_p1p2_cfg30_s18"
    s2_dir.mkdir(parents=True, exist_ok=True)
    front_view = SWING_CACHE / "views" / "front.png"
    s2_d3d_glb = s2_dir / "d3d_cfg30_s18.glb"
    print("[2/4] Running S2: P1(S1)->P2 Direct3D-V3 1536 (cfg=3.0, steps=18)...", flush=True)
    s2_d3d_dt = _run_trellis_cli([
        str(front_view), str(s2_d3d_glb),
        "--model", "direct3d", "--res", "1536", "--seed", "42", "--no-texture",
        "--coarse-mesh", str(s1_glb),
        "--d3d-steps", "18", "--d3d-cfg", "3.0", "--d3d-max-tokens", "50000",
    ], cwd=s2_dir)
    s2_fused_glb = s2_dir / "s2_fused.glb"
    s2_world_stl = s2_dir / "s2_world.stl"
    s2_fuse = run_worker(REPO_ROOT, [
        "fuse-p2",
        "--refined-glb", str(s2_d3d_glb),
        "--base-glb", str(s1_glb),
        "--transforms", str(tr_v4),
        "--output", str(s2_fused_glb),
        "--output-world-stl", str(s2_world_stl),
        "--decimation-target", "1000000",
    ], timeout=600)
    s2_stl = s2_dir / "S2_150mm.stl"
    flatten_base_at_z(normalize_mesh_to_150mm(load_mesh(s2_world_stl), target_height_mm=150.0), cut_z_mm=0.20).export(s2_stl)
    s2_eval = evaluate_candidate_full(s2_stl, "S2_p1p2_cfg30_s18", s2_dir / "eval", cameras_mm=cams, input_masks=masks, run_slice=False)
    report["S2_p1p2_cfg30_s18"] = {"d3d_elapsed_s": s2_d3d_dt, "fuse": s2_fuse.get("metrics"), "eval": s2_eval}

    # --- S3: PURE Direct3D-V3 1536 (NO coarse mesh!) at CFG=3.2, steps=18 on full front.png ---
    s3_dir = SWING_OUT / "S3_d3d_pure_cfg32_s18"
    s3_dir.mkdir(parents=True, exist_ok=True)
    s3_glb = s3_dir / "d3d_pure_1536.glb"
    print("[3/4] Running S3: PURE Direct3D-V3 1536 (NO coarse mesh, cfg=3.2, steps=18)...", flush=True)
    s3_dt = _run_trellis_cli([
        str(front_view), str(s3_glb),
        "--model", "direct3d", "--res", "1536", "--seed", "42", "--no-texture",
        "--d3d-steps", "18", "--d3d-cfg", "3.2", "--d3d-max-tokens", "50000",
    ], cwd=s3_dir)
    # Clean negative shells & decimate via fuse-p2 --no-rear-blend so mesh is watertight Z-up
    s3_clean_glb = s3_dir / "s3_clean.glb"
    s3_world_stl = s3_dir / "s3_world.stl"
    s3_fuse = run_worker(REPO_ROOT, [
        "fuse-p2",
        "--refined-glb", str(s3_glb),
        "--base-glb", str(s3_glb),
        "--no-rear-blend",
        "--output", str(s3_clean_glb),
        "--output-world-stl", str(s3_world_stl),
        "--decimation-target", "1000000",
    ], timeout=600)
    s3_stl = s3_dir / "S3_150mm.stl"
    flatten_base_at_z(normalize_mesh_to_150mm(load_mesh(s3_world_stl), target_height_mm=150.0), cut_z_mm=0.20).export(s3_stl)
    s3_eval = evaluate_candidate_full(s3_stl, "S3_d3d_pure_cfg32_s18", s3_dir / "eval", cameras_mm=cams, input_masks=masks, run_slice=False)
    report["S3_d3d_pure_cfg32_s18"] = {"d3d_elapsed_s": s3_dt, "fuse": s3_fuse.get("metrics"), "eval": s3_eval}

    # --- S4: ROI 1:1 Head+Hands High-Res Test (front_head_crop.png: face & hands at 4x pixel density!) ---
    s4_dir = SWING_OUT / "S4_roi_head_hands"
    s4_dir.mkdir(parents=True, exist_ok=True)
    roi_img = SWING_CACHE / "p2_experiments" / "front_head_crop.png"
    print("[4/4] Running S4a (Direct3D-V3 1536 ROI) & S4b (Pixal3D 1536 ROI) on front_head_crop.png...", flush=True)

    # S4a: Direct3D-V3 1536 pure on ROI crop
    s4a_glb = s4_dir / "s4a_d3d_roi_1536.glb"
    s4a_dt = _run_trellis_cli([
        str(roi_img), str(s4a_glb),
        "--model", "direct3d", "--res", "1536", "--seed", "42", "--no-texture",
        "--d3d-steps", "18", "--d3d-cfg", "3.2", "--d3d-max-tokens", "48000",
    ], cwd=s4_dir)
    s4a_clean = s4_dir / "s4a_clean.glb"
    run_worker(REPO_ROOT, [
        "fuse-p2", "--refined-glb", str(s4a_glb), "--base-glb", str(s4a_glb),
        "--no-rear-blend", "--output", str(s4a_clean), "--decimation-target", "800000",
    ], timeout=600)
    s4a_r = _render_roi_board(s4a_clean, s4_dir / "renders_s4a_d3d", "S4a: D3D-V3 1536 ROI (cfg3.2)")

    # S4b: Pixal3D 1536 on ROI crop (fov=12 deg near-ortho, steps=24, dump-post + band 1)
    s4b_glb = s4_dir / "s4b_pixal_roi_1536.glb"
    s4b_post = s4_dir / "s4b_pixal_roi_1536.post"
    s4b_dt = _run_trellis_cli([
        str(roi_img), str(s4b_glb),
        "--model", "pixal3d", "--res", "1536", "--seed", "42", "--no-texture",
        "--fov", "12", "--steps", "24", "--band", "1", "--dump-post", str(s4b_post),
    ], cwd=s4_dir)
    s4b_mesh = s4b_glb
    if s4b_post.is_file():
        trellis.post_to_glb(s4b_post, s4b_glb, y_up=True)
    s4b_r = _render_roi_board(s4b_mesh, s4_dir / "renders_s4b_pixal", "S4b: Pixal3D 1536 ROI (fov12 s24)")

    report["S4_roi"] = {
        "S4a_d3d_1536": {"elapsed_s": s4a_dt, **s4a_r},
        "S4b_pixal3d_1536": {"elapsed_s": s4b_dt, **s4b_r},
    }

    # Compose Swing Tuning Comparison Board (Rodin Raw | Old P1+P2 cfg4 s15 | S1 | S2 | S3)
    tile = 340
    cols = [
        ("closeup_face_front.png", "Face Front"),
        ("closeup_face_left.png", "Face Left"),
        ("closeup_crown_34.png", "Crown 3/4"),
        ("closeup_hands_34.png", "Hands 3/4"),
        ("view_rear.png", "Rear"),
    ]
    rows = [
        ("Rodin Raw",       BENCHMARK_DIR / "eval_baseline_rodin/renders"),
        ("Old P1+P2 c4 s15", BENCHMARK_DIR / "eval_baseline_p1p2/renders"),
        ("S1: P1 Mask s24", s1_dir / "eval/renders"),
        ("S2: P1+P2 c3 s18", s2_dir / "eval/renders"),
        ("S3: D3D Pure c3.2", s3_dir / "eval/renders"),
    ]
    board = Image.new("RGB", (tile * len(cols), tile * len(rows)), (242, 242, 242))
    dr = ImageDraw.Draw(board)
    for r_i, (lbl, rdir) in enumerate(rows):
        for c_i, (fn, cn) in enumerate(cols):
            p = rdir / fn
            if p.is_file():
                im = Image.open(p).convert("RGB").resize((tile, tile), Image.Resampling.LANCZOS)
                board.paste(im, (c_i * tile, r_i * tile))
                dr.rectangle([c_i * tile, r_i * tile, c_i * tile + 215, r_i * tile + 20], fill=(245, 245, 245))
                dr.text((c_i * tile + 6, r_i * tile + 4), f"{lbl} · {cn}", fill=(15, 15, 15))
    board.save(SWING_OUT / "BOARD_SWING_TUNING_5WAY.jpg", quality=92)

    # Compose ROI comparison board (S4a vs S4b)
    im_a = Image.open(s4_dir / "renders_s4a_d3d/roi_strip.jpg").convert("RGB")
    im_b = Image.open(s4_dir / "renders_s4b_pixal/roi_strip.jpg").convert("RGB")
    roi_b = Image.new("RGB", (max(im_a.width, im_b.width), im_a.height + im_b.height), (242, 242, 242))
    roi_b.paste(im_a, (0, 0))
    roi_b.paste(im_b, (0, im_a.height))
    roi_b.save(SWING_OUT / "BOARD_SWING_ROI_HEAD_HANDS.jpg", quality=92)

    (SWING_OUT / "swing_tuning_summary.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"ok": True, "board": str(SWING_OUT / "BOARD_SWING_TUNING_5WAY.jpg"), "roi_board": str(SWING_OUT / "BOARD_SWING_ROI_HEAD_HANDS.jpg")}, indent=2))


if __name__ == "__main__":
    main()
