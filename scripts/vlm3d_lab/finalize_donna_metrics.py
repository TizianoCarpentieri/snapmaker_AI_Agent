"""Finalize watertight, tilt-leveled 150 mm STLs for D2/D3, run DfAM + real Snapmaker Orca 2.4.2 slice on D3.
Pure CPU (zero GPU)."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import manifold3d as md
import numpy as np
import trimesh

from u1tools.mesh import load_mesh, _export
from vlm3d_lab.benchmark import REPO_ROOT, normalize_mesh_to_150mm, run_u1_json
from vlm3d_lab.geom_ops import flatten_base_at_z

DONNA_RUNS = REPO_ROOT / "models" / "local_tuning_rnd" / "donna_runs"


def _level_pedestal_tilt(mesh: trimesh.Trimesh) -> tuple[trimesh.Trimesh, float]:
    """Fit bottom pedestal rim plane across 36 azimuthal sectors via SVD and level to Z=0."""
    work = mesh.copy()
    bmin0, bmax0 = work.bounds
    h0 = float(bmax0[2] - bmin0[2])
    v0 = np.asarray(work.vertices, dtype=np.float64)
    vl = v0[v0[:, 2] < float(bmin0[2]) + max(6.0, h0 * 0.12)]
    leveled_deg = 0.0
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
    return work, leveled_deg


def repair_level_150mm(world_stl: Path, dst_stl: Path) -> dict[str, Any]:
    """Load upright world STL, resolve float32 pinch edges via manifold3d at 150 mm, level pedestal tilt & export."""
    m = normalize_mesh_to_150mm(load_mesh(world_stl), target_height_mm=150.0)
    m, leveled_deg = _level_pedestal_tilt(m)
    m = normalize_mesh_to_150mm(m, target_height_mm=150.0)

    # Resolve any float32 pinch edges via manifold3d and take crisp flat cut at Z=0.65 mm
    mc = flatten_base_at_z(m, cut_z_mm=0.65)
    mc = normalize_mesh_to_150mm(mc, target_height_mm=150.0)
    shells = mc.split(only_watertight=False, repair=False)
    pos = [s for s in shells if s.is_watertight and s.volume > 0]
    if pos:
        max_v = max(float(s.volume) for s in pos)
        mc = trimesh.util.concatenate([s for s in pos if float(s.volume) >= max_v * 1e-5 or len(s.faces) >= 200])

    # Export with u1tools _export (auto-resolves float32 STL pinch vertices while keeping Z=0 floor flat)
    _export(mc, dst_stl)
    dfam = run_u1_json(["dfam", str(dst_stl)])
    return {
        "stl": str(dst_stl),
        "leveled_deg": leveled_deg,
        "watertight": bool(dfam.get("watertight")),
        "fits_safe_bed": bool(dfam.get("fits_safe_bed")),
        "bed_contact_area_mm2": dfam.get("bed_contact_area_mm2"),
        "min_wall_mm": dfam.get("min_wall_mm"),
        "overhang_area_mm2": (dfam.get("overhang") or {}).get("area_mm2"),
        "volume_cm3": round(float(dfam.get("volume_mm3") or 0.0) / 1000.0, 2),
        "extents_mm": dfam.get("extents_mm"),
        "triangles": dfam.get("triangle_count"),
    }


def main() -> None:
    summary_path = DONNA_RUNS / "donna_tuning_summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))

    for key, sub, fname in [
        ("D2_p1p2_raw_cfg35_s18", "D2_p1p2_raw_cfg35_s18", "D2_raw_cfg35_s18_150mm_wt.stl"),
        ("D3_p1p2_fft_cfg28_s22", "D3_p1p2_fft_cfg28_s22", "D3_fft_cfg28_s22_150mm_wt.stl"),
    ]:
        w_stl = DONNA_RUNS / sub / "fused_world.stl"
        dst = DONNA_RUNS / sub / fname
        res = repair_level_150mm(w_stl, dst)
        summary[key]["dfam_watertight"] = res
        print(f"[WT] {key}: wt={res['watertight']}, tilt={res['leveled_deg']}deg, bed={res['bed_contact_area_mm2']} mm2, wall={res['min_wall_mm']} mm, vol={res['volume_cm3']} cm3, ext={res['extents_mm']}", flush=True)

    # Real Snapmaker Orca 2.4.2 slicing + check-gcode on D3 winner!
    d3_wt = DONNA_RUNS / "D3_p1p2_fft_cfg28_s22" / "D3_fft_cfg28_s22_150mm_wt.stl"
    slice_dir = DONNA_RUNS / "D3_p1p2_fft_cfg28_s22" / "slice_orca"
    slice_dir.mkdir(parents=True, exist_ok=True)
    sl_res = run_u1_json(["slice", str(d3_wt), "-d", str(slice_dir), "--layer-height", "0.16", "--supports", "tree"], timeout=600)
    gcode_check = None
    if sl_res.get("ok") and sl_res.get("gcode"):
        gcode_check = run_u1_json(["check-gcode", sl_res["gcode"]], timeout=120)
    summary["D3_p1p2_fft_cfg28_s22"]["slice_orca"] = {
        "ok": sl_res.get("ok"),
        "estimated_time_s": (sl_res.get("estimates") or {}).get("time_s"),
        "estimated_grams": (sl_res.get("estimates") or {}).get("filament_g"),
        "gcode_ok": (gcode_check or {}).get("ok"),
        "extrusion_z_max_mm": ((gcode_check or {}).get("extrusion_bbox") or {}).get("z_max"),
        "slice_raw_err": sl_res.get("error"),
    }
    print(f"[SLICE D3] {summary['D3_p1p2_fft_cfg28_s22']['slice_orca']}", flush=True)

    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
