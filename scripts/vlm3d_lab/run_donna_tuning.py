"""GPU parameter-tuning suite for donna_nera_oro (4 real smartphone photos) on RTX 3090:
  - D1: Pixal3D MV 1536 with VLM-calibrated azimuths (0,74,180,265), EL=14 deg, MapAnything FoV=35.5 deg,
        tuned sampler (ss=20/6.5, shape=20/6.0).
  - D2: P1 -> P2 Direct3D-V3 1536 --coarse-mesh on RAW front photo (cfg=3.5, steps=18) + fuse-p2.
  - D3: P1 -> P2 Direct3D-V3 1536 --coarse-mesh on VLM FFT DE-STRIPED front photo (cfg=2.8, steps=22) + fuse-p2.
  - Compares all 3 directly against Rodin Orig MCP (part.3mf) under identical 7-view + 1:1 face cameras.
"""
from __future__ import annotations

import json
import math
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
from vlm3d_lab.benchmark import REPO_ROOT, normalize_mesh_to_150mm, run_u1_json
from vlm3d_lab.geom_ops import flatten_base_at_z

OUT_ROOT = REPO_ROOT / "models" / "local_tuning_rnd"
DONNA_IN = OUT_ROOT / "donna_inputs"
DONNA_OUT = OUT_ROOT / "donna_runs"
RODIN_DONNA_3MF = REPO_ROOT / "models" / "donna_nera_oro" / "rodin_orig_mcp" / "part.3mf"


def _level_and_scale_150mm(src_path: Path, dst_stl: Path) -> dict[str, Any]:
    """Scale to 150 mm, solidify if hollow, level pedestal tilt, ensure clean Z=0 flat base."""
    m = load_mesh(src_path)
    # Check if already near-solid (volume > 50% of Rodin's ~210 cm^3 at 150 mm)
    m150 = normalize_mesh_to_150mm(m, target_height_mm=150.0)
    tmp_raw = dst_stl.with_name(dst_stl.stem + "_pre_solid.stl")
    m150.export(tmp_raw)
    # Run u1 mesh solidify --level-tilt for clean level pedestal on smartphone elevation photos!
    sol_res = run_u1_json(["mesh", "solidify", str(tmp_raw), "-o", str(dst_stl), "--level-tilt"], timeout=300)
    if not sol_res.get("ok") or not dst_stl.is_file():
        # Fallback: direct flat base cut on m150
        m_flat = flatten_base_at_z(m150, cut_z_mm=0.35)
        m_flat = normalize_mesh_to_150mm(m_flat, target_height_mm=150.0)
        m_flat.export(dst_stl)
        return {"method": "flatten_fallback", "solidify_err": sol_res.get("error")}
    # Re-normalize final height cleanly to 150.0 mm on Z=0
    mf = normalize_mesh_to_150mm(load_mesh(dst_stl), target_height_mm=150.0)
    mf.export(dst_stl)
    tmp_raw.unlink(missing_ok=True)
    return {"method": "solidify_level_tilt", "solidify": sol_res}


def render_donna_views(mesh_path: Path, out_dir: Path, label: str, *, rot_z_deg: float = 0.0) -> dict[str, Any]:
    """Render standardized 6 angles + 1:1 face/butterfly close-ups for donna_nera_oro."""
    out_dir.mkdir(parents=True, exist_ok=True)
    m = normalize_mesh_to_150mm(load_mesh(mesh_path), target_height_mm=150.0, rot_z_deg=rot_z_deg)
    bmin, bmax = m.bounds
    center = 0.5 * (bmin + bmax)
    diag = float(np.linalg.norm(bmax - bmin))
    dist = diag * 1.45
    sz = 480

    # Face center on 150 mm bust sits near Z ~ 104 mm, slightly right of center
    face_c = np.array([2.0, -5.0, 102.0])
    cam_specs = [
        ("face_1to1", face_c + np.array([0.0, -165.0, 15.0]), face_c, 22.0),
        ("front",     center + np.array([0.0, -1.0, 0.18]) * dist, center, 34.0),
        ("right74",   center + np.array([0.96, -0.28, 0.18]) * dist, center, 34.0),
        ("rear",      center + np.array([0.0, 1.0, 0.18]) * dist, center, 34.0),
        ("left265",   center + np.array([-0.99, -0.09, 0.18]) * dist, center, 34.0),
        ("top",       center + np.array([0.0, -0.001, 1.0]) * dist, center, 34.0),
        ("bottom",    center + np.array([0.0, 0.001, -1.0]) * dist, center, 34.0),
    ]
    tiles = []
    for vname, eye, tgt, fov in cam_specs:
        up = (0, 1, 0) if vname in ("top", "bottom") else (0, 0, 1)
        cam = make_look_at_camera(vname, eye, tgt, width=sz, height=sz, hfov_deg=fov, up=up, near=5.0)
        rr = render_pinhole(m, cam, base_color=(194, 198, 204))
        im = Image.fromarray(rr.rgb)
        ImageDraw.Draw(im).text((8, 8), f"{label} · {vname}", fill=(20, 20, 20))
        im.save(out_dir / f"{vname}.png")
        tiles.append(im)

    strip = Image.new("RGB", (sz * len(tiles), sz), (242, 242, 242))
    for i, im in enumerate(tiles):
        strip.paste(im, (i * sz, 0))
    strip.save(out_dir / "strip_7views.jpg", quality=92)
    return {"extents_mm": [round(float(x), 2) for x in m.extents], "tris": int(len(m.faces))}


def run_d3d_p2_and_fuse(
    *,
    tag: str,
    coarse_glb: Path,
    front_img: Path,
    transforms_json: Path,
    out_dir: Path,
    cfg: float,
    steps: int,
    max_tokens: int = 52000,
    seed: int = 42,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    env_ai3d = REPO_ROOT / ".venv-ai3d"
    exe = trellis.binary(env_ai3d)
    assert exe is not None and exe.is_file(), "trellis-cli.exe not found"

    d3d_glb = out_dir / "d3d_raw_1536.glb"
    cmd = [
        str(exe), str(front_img), str(d3d_glb),
        "--model", "direct3d",
        "--models", str(trellis.weights_dir(env_ai3d)),
        "--res", "1536",
        "--seed", str(seed),
        "--no-texture",
        "--coarse-mesh", str(coarse_glb),
        "--d3d-steps", str(steps),
        "--d3d-cfg", str(cfg),
        "--d3d-max-tokens", str(max_tokens),
    ]
    child_env = trellis.runtime_env({
        k: v for k, v in os.environ.items()
        if k.upper() not in {"PRINTER_API_KEY", "SNAPMAKER_U1_API_KEY", "FAL_KEY", "PYTHONPATH"}
    })
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, cwd=out_dir, env=child_env, stdout=sys.stderr, stderr=sys.stderr, timeout=2400)
    d3d_s = round(time.perf_counter() - t0, 2)
    if proc.returncode != 0 or not d3d_glb.is_file():
        raise RuntimeError(f"Direct3D-V3 failed for {tag} (rc={proc.returncode})")

    fused_glb = out_dir / "fused_p2.glb"
    world_stl = out_dir / "fused_world.stl"
    fuse_res = run_worker(REPO_ROOT, [
        "fuse-p2",
        "--refined-glb", str(d3d_glb),
        "--base-glb", str(coarse_glb),
        "--transforms", str(transforms_json),
        "--output", str(fused_glb),
        "--output-world-stl", str(world_stl),
        "--decimation-target", "1000000",
    ], timeout=600)

    part_stl = out_dir / f"{tag}_150mm.stl"
    lvl = _level_and_scale_150mm(world_stl, part_stl)
    dfam = run_u1_json(["dfam", str(part_stl)])
    r_info = render_donna_views(part_stl, out_dir / "renders", tag)
    return {
        "tag": tag,
        "cfg": cfg,
        "steps": steps,
        "max_tokens": max_tokens,
        "front_img": str(front_img),
        "d3d_elapsed_s": d3d_s,
        "fuse": fuse_res,
        "level": lvl,
        "part_stl": str(part_stl),
        "dfam": {
            "ok": dfam.get("ok"),
            "watertight": dfam.get("watertight"),
            "bed_contact_area_mm2": dfam.get("bed_contact_area_mm2"),
            "min_wall_mm": dfam.get("min_wall_mm"),
            "overhang_area_mm2": (dfam.get("overhang") or {}).get("area_mm2"),
            "volume_cm3": round(float(dfam.get("volume_mm3", 0.0)) / 1000.0, 2),
        },
        "renders": r_info,
    }


def main() -> None:
    DONNA_OUT.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {}

    # 0. Render Rodin Orig MCP reference under identical cameras
    print("[0/4] Rendering Rodin Orig MCP reference...", flush=True)
    # Check Rodin orientation (Rodin donna_orig_mcp faces -Y or +Y? Inspecting renders will verify!)
    rod_dir = DONNA_OUT / "rodin_orig_ref"
    report["rodin_orig_mcp"] = render_donna_views(RODIN_DONNA_3MF, rod_dir / "renders", "Rodin Orig MCP")
    dfam_rod = run_u1_json(["dfam", str(RODIN_DONNA_3MF)])
    report["rodin_orig_mcp"]["dfam"] = {
        "ok": dfam_rod.get("ok"),
        "watertight": dfam_rod.get("watertight"),
        "bed_contact_area_mm2": dfam_rod.get("bed_contact_area_mm2"),
        "min_wall_mm": dfam_rod.get("min_wall_mm"),
        "overhang_area_mm2": (dfam_rod.get("overhang") or {}).get("area_mm2"),
        "volume_cm3": round(float(dfam_rod.get("volume_mm3", 0.0)) / 1000.0, 2),
    }

    # 1. Prepare P1 transforms using VLM framing-normalized 1600x1600 RGBA cutouts!
    d_norm = DONNA_IN / "normalized_1600"
    d1_dir = DONNA_OUT / "D1_p1_mv1536_s20_cfg60"
    d1_dir.mkdir(parents=True, exist_ok=True)
    print("[1/4] Preparing calibrated transforms for donna_nera_oro (normalized 1600, az=0,74,180,265, el=15, fov=46.2)...", flush=True)
    prep_res = run_u1_json([
        "mv-reconstruct",
        str(d_norm / "front_rgba.png"),
        str(d_norm / "right_rgba.png"),
        str(d_norm / "back_rgba.png"),
        str(d_norm / "left_rgba.png"),
        "-d", str(d1_dir),
        "--azimuths", "0,74,180,265",
        "--elevation", "15",
        "--fov", "46.2",
        "--resolution", "1536",
        "--consistency-policy", "report_only",
        "--skip-reconstruct",
    ], timeout=300)
    transforms_json = Path(prep_res.get("transforms") or (d1_dir / "mv_work" / "square" / "transforms.json"))
    if not transforms_json.is_file():
        raise RuntimeError(f"transforms.json missing after prep: {prep_res}")

    # Run P1 Pixal3D MV 1536 (reuse cached mv_base.glb if already generated!)
    mv_base_glb = d1_dir / "mv_base.glb"
    d1_world_stl = d1_dir / "d1_world.stl"
    d1_stl = d1_dir / "D1_p1_mv1536_150mm.stl"
    if mv_base_glb.is_file() and d1_stl.is_file():
        print("[1/4] Reusing completed D1 (mv_base.glb & D1_p1_mv1536_150mm.stl)...", flush=True)
        d1_elapsed = 0.0
        d1_worker = {"metrics": {"cached": True}}
        d1_lvl = {"cached": True}
    else:
        print("[1/4] Running D1: Pixal3D MV 1536 (ss=20/6.5, shape=20/6.0)...", flush=True)
        t0 = time.perf_counter()
        d1_worker = run_worker(REPO_ROOT, [
            "reconstruct",
            "--transforms", str(transforms_json),
            "--output", str(mv_base_glb),
            "--output-world-stl", str(d1_world_stl),
            "--resolution", "1536",
            "--seed", "42",
            "--ss-steps", "20", "--ss-cfg", "6.5",
            "--shape-steps", "20", "--shape-cfg", "6.0",
            "--remesh-band", "1.0",
            "--decimation-target", "1000000",
        ], timeout=1200)
        d1_elapsed = round(time.perf_counter() - t0, 2)
        d1_lvl = _level_and_scale_150mm(d1_world_stl, d1_stl)
    d1_dfam = run_u1_json(["dfam", str(d1_stl)])
    d1_rend = render_donna_views(d1_stl, d1_dir / "renders", "D1: P1 MV1536 s20")
    report["D1_p1_mv1536"] = {
        "elapsed_s": d1_elapsed,
        "worker_metrics": d1_worker.get("metrics"),
        "level": d1_lvl,
        "part_stl": str(d1_stl),
        "dfam": {
            "ok": d1_dfam.get("ok"),
            "watertight": d1_dfam.get("watertight"),
            "bed_contact_area_mm2": d1_dfam.get("bed_contact_area_mm2"),
            "min_wall_mm": d1_dfam.get("min_wall_mm"),
            "overhang_area_mm2": (d1_dfam.get("overhang") or {}).get("area_mm2"),
            "volume_cm3": round(float(d1_dfam.get("volume_mm3", 0.0)) / 1000.0, 2),
        },
        "renders": d1_rend,
    }

    # 2. Run D2: P1 -> P2 Direct3D-V3 1536 on RAW normalized front (cfg=3.5, steps=18)
    print("[2/4] Running D2: P1->P2 Direct3D-V3 1536 RAW front (cfg=3.5, steps=18)...", flush=True)
    sq_raw_front = d_norm / "front_rgba.png"
    report["D2_p1p2_raw_cfg35_s18"] = run_d3d_p2_and_fuse(
        tag="D2_raw_cfg35_s18",
        coarse_glb=mv_base_glb,
        front_img=sq_raw_front,
        transforms_json=transforms_json,
        out_dir=DONNA_OUT / "D2_p1p2_raw_cfg35_s18",
        cfg=3.5, steps=18, max_tokens=52000,
    )

    # 3. Run D3: P1 -> P2 Direct3D-V3 1536 on VLM FFT DE-STRIPED normalized front (cfg=2.8, steps=22)
    print("[3/4] Running D3: P1->P2 Direct3D-V3 1536 FFT de-striped front (cfg=2.8, steps=22)...", flush=True)
    sq_fft_front = d_norm / "front_destriped_rgba.png"
    report["D3_p1p2_fft_cfg28_s22"] = run_d3d_p2_and_fuse(
        tag="D3_fft_cfg28_s22",
        coarse_glb=mv_base_glb,
        front_img=sq_fft_front,
        transforms_json=transforms_json,
        out_dir=DONNA_OUT / "D3_p1p2_fft_cfg28_s22",
        cfg=2.8, steps=22, max_tokens=52000,
    )

    # 4. Compose 4-row x 7-col comparison board (Rodin Orig MCP vs D1 vs D2 vs D3)
    print("[4/4] Composing donna_nera_oro 4-way comparison board...", flush=True)
    rows_dirs = [
        DONNA_OUT / "rodin_orig_ref/renders/strip_7views.jpg",
        d1_dir / "renders/strip_7views.jpg",
        DONNA_OUT / "D2_p1p2_raw_cfg35_s18/renders/strip_7views.jpg",
        DONNA_OUT / "D3_p1p2_fft_cfg28_s22/renders/strip_7views.jpg",
    ]
    imgs = [Image.open(p).convert("RGB") for p in rows_dirs]
    bw = imgs[0].width
    bh = sum(im.height for im in imgs)
    board = Image.new("RGB", (bw, bh), (242, 242, 242))
    y = 0
    for im in imgs:
        board.paste(im, (0, y))
        y += im.height
    # Resize cleanly to ~2100 px wide for crisp lightweight docs JPG
    scale = 2100.0 / bw
    board_sm = board.resize((int(bw * scale), int(bh * scale)), Image.Resampling.LANCZOS)
    board_sm.save(DONNA_OUT / "BOARD_DONNA_TUNING_4WAY.jpg", quality=92)

    (DONNA_OUT / "donna_tuning_summary.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"ok": True, "board": str(DONNA_OUT / "BOARD_DONNA_TUNING_4WAY.jpg")}, indent=2))


if __name__ == "__main__":
    main()
