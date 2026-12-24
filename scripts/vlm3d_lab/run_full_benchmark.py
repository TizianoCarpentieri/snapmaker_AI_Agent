"""Run the full 5-way v2 benchmark (Baseline Rodin, Baseline P1+P2, Track 1, Track 2, Track 3)
including real Snapmaker Orca 2.4.2 CLI slicing, u1 check-gcode, and master comparison boards.
"""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from u1tools.paths import which_slicer
from vlm3d_lab.benchmark import (
    BENCHMARK_DIR,
    REPO_ROOT,
    build_mm_cameras,
    load_input_masks,
    run_u1_json,
)
from vlm3d_lab.track1_local_gpu import run_track1
from vlm3d_lab.track2_surgical_deform import run_track2
from vlm3d_lab.track3_blueprint_hybrid import run_track3
from vlm3d_lab.vlm_grid import make_side_by_side_grid_board, save_json


def slice_existing_baseline(eval_dir: Path) -> dict[str, Any]:
    """Run real Snapmaker Orca 2.4.2 CLI slicing + check-gcode on an already-evaluated baseline."""
    sc_path = eval_dir / "scorecard.json"
    sc = json.loads(sc_path.read_text(encoding="utf-8"))
    part_3mf = Path(sc["pillar_d_fdm"]["part_3mf"])
    slice_dir = eval_dir / "slice"
    slice_dir.mkdir(parents=True, exist_ok=True)

    override_cfg = slice_dir / "process_organic.json"
    base_proc = json.loads((REPO_ROOT / "profiles/local/snapmaker-u1/process.json").read_text(encoding="utf-8"))
    base_proc.update({
        "enable_support": "1",
        "support_type": "tree(auto)",
        "support_style": "organic",
        "tree_support_wall_count": "1",
        "support_threshold_angle": "25",
        "support_critical_regions_only": "0",
        "support_on_build_plate_only": "1",
        "support_top_z_distance": "0.18",
        "support_interface_spacing": "0.2",
        "layer_height": "0.16",
        "initial_layer_print_height": "0.2",
        "wall_loops": "3",
        "sparse_infill_density": "10%",
    })
    override_cfg.write_text(json.dumps(base_proc, indent=2), encoding="utf-8")

    _, slicer_bin = which_slicer(preferred_type="snapmaker-orca", cli_only=True)
    mach_p = (REPO_ROOT / "profiles/local/snapmaker-u1/machine.json").resolve()
    fil_p = (REPO_ROOT / "profiles/local/snapmaker-u1/filament_default.json").resolve()
    t0 = time.perf_counter()
    cmd = [
        str(slicer_bin),
        "--slice", "0",
        "--outputdir", str(slice_dir.resolve()),
        "--load-settings", f"{mach_p};{override_cfg.resolve()}",
        "--load-filaments", ";".join([str(fil_p)] * 4),
        "--arrange", "1",
        str(part_3mf.resolve()),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=600)
    elapsed = round(time.perf_counter() - t0, 2)
    gcodes = sorted(slice_dir.glob("*.gcode"))
    if p.returncode == 0 and gcodes:
        gc = run_u1_json(["check-gcode", str(gcodes[0])], timeout=300)
        sc["pillar_d_fdm"]["slice"] = {"ok": True, "elapsed_s": elapsed, "gcode": str(gcodes[0])}
        sc["pillar_d_fdm"]["gcode_check"] = {
            "ok": gc.get("ok"),
            "summary_it": gc.get("summary_it"),
            "estimated_time_s": (gc.get("metadata") or {}).get("estimated_time_seconds"),
            "estimated_time_str": (gc.get("metadata") or {}).get("estimated_time_str"),
            "filament_used_g": (gc.get("metadata") or {}).get("filament_used_g"),
            "extrusion_bbox": gc.get("extrusion_bbox"),
            "issues": gc.get("issues"),
        }
    else:
        sc["pillar_d_fdm"]["slice"] = {"ok": False, "elapsed_s": elapsed, "rc": p.returncode, "error": (p.stderr or p.stdout)[-500:]}
    save_json(sc, sc_path)
    return sc


def build_master_comparison_board(candidates: list[tuple[str, Path]], out_path: Path) -> None:
    """Build a 5-row x 6-col master visual matrix: [face_front | face_left | crown_34 | hands_34 | rocks_34 | bottom]."""
    tile = 340
    cols = [
        ("closeup_face_front.png", "Face Front"),
        ("closeup_face_left.png", "Face Left"),
        ("closeup_crown_34.png", "Crown 3/4"),
        ("closeup_hands_34.png", "Hands 3/4"),
        ("closeup_rocks_34.png", "Rocks & Base"),
        ("view_bottom.png", "Bottom (Z=0)"),
    ]
    board = Image.new("RGB", (tile * len(cols), tile * len(candidates)), (242, 242, 242))
    draw = ImageDraw.Draw(board)
    for r_idx, (label, rdir) in enumerate(candidates):
        for c_idx, (fname, cname) in enumerate(cols):
            p = rdir / fname
            if p.is_file():
                im = Image.open(p).convert("RGB").resize((tile, tile), Image.Resampling.LANCZOS)
                board.paste(im, (c_idx * tile, r_idx * tile))
                draw.rectangle([c_idx * tile, r_idx * tile, c_idx * tile + 210, r_idx * tile + 20], fill=(245, 245, 245))
                draw.text((c_idx * tile + 6, r_idx * tile + 4), f"{label} · {cname}", fill=(15, 15, 15))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path, quality=93)


def main() -> None:
    results: dict[str, Any] = {}
    for bkey, bdir in (
        ("baseline_rodin", BENCHMARK_DIR / "eval_baseline_rodin"),
        ("baseline_p1p2", BENCHMARK_DIR / "eval_baseline_p1p2"),
    ):
        sc_p = bdir / "scorecard.json"
        sc_prev = json.loads(sc_p.read_text(encoding="utf-8")) if sc_p.is_file() else {}
        if ((sc_prev.get("pillar_d_fdm") or {}).get("slice") or {}).get("ok"):
            print(f"[cached] {bkey} already sliced cleanly.", flush=True)
            results[bkey] = sc_prev
        else:
            print(f"[slicing] {bkey}...", flush=True)
            results[bkey] = slice_existing_baseline(bdir)

    print("[3/5] Running Track 1 v2 (VLM-Pure-Local)...", flush=True)
    results["track1_vlm_local"] = run_track1(BENCHMARK_DIR / "track1_vlm_local", run_slice=True)
    print("[4/5] Running Track 2 v2 (VLM Surgical Deformation on Rodin)...", flush=True)
    results["track2_vlm_surgical"] = run_track2(BENCHMARK_DIR / "track2_vlm_surgical", run_slice=True)
    print("[5/5] Running Track 3 v2 (VLM-First Blueprint + Parametric CAD + Hero)...", flush=True)
    results["track3_vlm_blueprint"] = run_track3(BENCHMARK_DIR / "track3_vlm_blueprint", run_slice=True)

    # Generate 4x face comparison grids for all 3 v2 tracks
    masks = load_input_masks()
    gdir = BENCHMARK_DIR / "exp1_swing_grids"
    for key, tdir in (
        ("track1", BENCHMARK_DIR / "track1_vlm_local/eval/renders"),
        ("track2", BENCHMARK_DIR / "track2_vlm_surgical/eval/renders"),
        ("track3", BENCHMARK_DIR / "track3_vlm_blueprint/eval/renders"),
    ):
        make_side_by_side_grid_board(
            masks["front"][0], tdir / "turn_front.png",
            gdir / f"compare_face_front_input_vs_{key}_v2.png",
            crop_box=(440, 330, 640, 530), left_title="INPUT FRONT", right_title=f"{key.upper()} v2 FRONT",
            upscale=4, major_step_px=20, minor_step_px=5,
        )

    # Build 5x6 master visual comparison board
    build_master_comparison_board([
        ("A: Rodin Raw", BENCHMARK_DIR / "eval_baseline_rodin/renders"),
        ("B: P1+P2 v3", BENCHMARK_DIR / "eval_baseline_p1p2/renders"),
        ("1: VLM-Local", BENCHMARK_DIR / "track1_vlm_local/eval/renders"),
        ("2: VLM-Surg", BENCHMARK_DIR / "track2_vlm_surgical/eval/renders"),
        ("3: VLM-Bluepr", BENCHMARK_DIR / "track3_vlm_blueprint/eval/renders"),
    ], BENCHMARK_DIR / "MASTER_BENCHMARK_5WAY.jpg")

    save_json(results, BENCHMARK_DIR / "master_scorecard.json")

    # Compact summary table to stdout
    summary = {}
    for k, r in results.items():
        pa = r["pillar_a_multiview"]
        pd = r["pillar_d_fdm"]
        gc = pd.get("gcode_check") or {}
        summary[k] = {
            "tris": r["triangles"],
            "front_iou": round(pa["per_view"]["front"]["iou"], 4),
            "left_iou": round(pa["per_view"]["left"]["iou"], 4),
            "clean_iou": pa["clean_mean_iou_front_left"],
            "clean_p95_px": pa["clean_mean_p95_px_front_left"],
            "dfam_ok": pd["dfam_ok"],
            "bed_mm2": pd["bed_contact_area_mm2"],
            "min_wall_mm": pd["min_wall_mm"],
            "overhang_mm2": pd["overhang_area_mm2"],
            "slice_ok": (pd.get("slice") or {}).get("ok"),
            "gcode_ok": gc.get("ok"),
            "time_str": gc.get("estimated_time_str"),
            "grams": gc.get("filament_used_g"),
            "z_max_gcode": ((gc.get("extrusion_bbox") or {}).get("max_mm") or [None, None, None])[2],
        }
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
