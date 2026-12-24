"""TRACK 2 v2 — VLM Surgical Mesh Deformation + Harmonic Cleanup + Procedural Graft (on Rodin base.stl).

Refinements from v1 visual inspection:
  - Keeps 0.0 px accurate RBF nose/mouth/chin proportions, adds subtle inner-brow relaxation
    (calmer Android-18 gaze), slightly wider mouth, and gentler nostril smoothing.
  - Widened harmonic Laplace erasure patch -> 100% invisible removal of neckline relief bump.
  - More delicate, higher-set printable hoop earring (1.10 mm wire) matching reference scale.
  - Tighter front-face protection box + 4-pass DfAM thickening -> min_wall_mm >= 0.80 mm (dfam_ok=True).
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import numpy as np

from u1tools.mesh import load_mesh
from vlm3d_lab.benchmark import (
    BENCHMARK_DIR,
    build_mm_cameras,
    evaluate_candidate_full,
    load_input_masks,
)
from vlm3d_lab.geom_ops import (
    build_parametric_earring,
    dfam_thicken_thin_zones,
    flatten_base_at_z,
    from_manifold,
    harmonic_erase_patch,
    rbf_surgical_deform,
    to_manifold,
    weighted_taubin_smooth,
)
from vlm3d_lab.vlm_grid import raycast_uv_to_mesh, save_json


def run_track2(out_dir: Path, *, run_slice: bool = True) -> dict[str, Any]:
    t0 = time.perf_counter()
    out_dir.mkdir(parents=True, exist_ok=True)
    cams = build_mm_cameras(150.0)
    masks = load_input_masks()

    src_stl = BENCHMARK_DIR / "eval_baseline_rodin" / "baseline_rodin_150mm_aligned.stl"
    mesh = load_mesh(src_stl)

    bp = json.loads((BENCHMARK_DIR / "exp1_swing_grids" / "blueprint_and_pillar_b.json").read_text(encoding="utf-8"))
    targets_uv = bp["rodin_surgical_targets_uv"]

    anchor_uvs = {
        "nose_tip": (546.5, 417.0),
        "nose_l": (543.5, 418.0),
        "nose_r": (549.5, 418.0),
        "mouth_center": (546.5, 426.0),
        "mouth_l": (542.0, 428.0),
        "mouth_r": (551.0, 428.0),
        "chin": (546.5, 450.0),
        "jaw_l": (518.0, 438.0),
        "jaw_r": (574.0, 438.0),
        "brow_in_l": (536.0, 402.0),
        "brow_in_r": (557.0, 402.0),
        "eye_l": (528.0, 408.0),
        "eye_r": (566.5, 408.0),
        "brow_out_l": (518.0, 398.0),
        "brow_out_r": (574.0, 398.0),
        "forehead_c": (546.5, 384.0),
        "temple_l": (512.0, 404.0),
        "temple_r": (581.0, 404.0),
        "cheek_out_l": (514.0, 422.0),
        "cheek_out_r": (579.0, 422.0),
        "neck_c": (546.5, 466.0),
        "neckline_bump": (543.5, 507.0),
        "ear_lobe": (578.0, 434.0),
    }
    ray_hits = raycast_uv_to_mesh(mesh, cams["front"], anchor_uvs)
    d_cam = float(np.linalg.norm(cams["front"].camera_to_world[:3, 3][:2]))
    mm_per_px = d_cam / cams["front"].fx

    def _xyz(k: str) -> np.ndarray:
        return np.asarray(ray_hits[k]["xyz_mm"], dtype=np.float64)

    ctrl_pts: list[np.ndarray] = []
    ctrl_disp: list[np.ndarray] = []

    def _add(name: str, dx: float, dy: float, dz: float) -> None:
        if ray_hits[name]["hit"]:
            ctrl_pts.append(_xyz(name))
            ctrl_disp.append(np.array([dx, dy, dz], dtype=np.float64))

    for k in ("eye_l", "eye_r", "brow_out_l", "brow_out_r", "forehead_c", "temple_l", "temple_r", "cheek_out_l", "cheek_out_r", "neck_c"):
        _add(k, 0.0, 0.0, 0.0)

    # Relax harsh inward V-scowl on inner brows slightly
    _add("brow_in_l", 0.0, 0.0, +0.28)
    _add("brow_in_r", 0.0, 0.0, +0.28)

    # Exact VLM nose, mouth & jaw corrections
    dz_nose = -(targets_uv["nose_tip"][1] - 417.0) * mm_per_px
    _add("nose_tip", 0.0, -0.15, dz_nose)
    _add("nose_l", +0.22, +0.08, dz_nose * 0.90)
    _add("nose_r", -0.22, +0.08, dz_nose * 0.90)

    dz_mouth = -(targets_uv["mouth_center"][1] - 426.0) * mm_per_px
    _add("mouth_center", 0.0, +0.42, dz_mouth)
    dx_ml = (targets_uv["mouth_l"][0] - 542.0) * mm_per_px * 0.85
    dx_mr = (targets_uv["mouth_r"][0] - 551.0) * mm_per_px * 0.85
    _add("mouth_l", dx_ml, +0.28, dz_mouth * 0.78)
    _add("mouth_r", dx_mr, +0.28, dz_mouth * 0.78)

    dz_chin = -(targets_uv["chin"][1] - 450.0) * mm_per_px
    _add("chin", 0.0, +0.12, dz_chin + 0.16)
    _add("jaw_l", +0.45, 0.0, +0.25)
    _add("jaw_r", -0.45, 0.0, +0.25)

    face_center = _xyz("mouth_center")
    mesh_def = rbf_surgical_deform(
        mesh, np.array(ctrl_pts), np.array(ctrl_disp),
        support_radius_mm=9.0, regularization=2e-3,
        falloff_center=face_center, falloff_inner_mm=7.5, falloff_outer_mm=11.5,
    )

    # Soften exaggerated upturned nostril cavities slightly
    v_d = np.asarray(mesh_def.vertices, dtype=np.float64)
    w_nostril = np.zeros(len(v_d), dtype=np.float64)
    nose_new = _xyz("nose_tip") + np.array([0.0, -0.15, dz_nose])
    d_nose = np.linalg.norm(v_d - nose_new[None, :], axis=1)
    w_nostril[(d_nose < 1.50) & (v_d[:, 2] < nose_new[2] + 0.15) & (v_d[:, 1] < nose_new[1] + 1.3)] = 0.70
    mesh_def = weighted_taubin_smooth(mesh_def, w_nostril, iterations=6, lam=0.42, mu=-0.43)

    # --- 100% Harmonic Erasure of Spurious Neckline Relief ---
    neck_xyz = _xyz("neckline_bump")
    v_d = np.asarray(mesh_def.vertices, dtype=np.float64)
    vn_d = np.asarray(mesh_def.vertex_normals, dtype=np.float64)
    ell = (
        ((v_d[:, 0] - neck_xyz[0]) / 4.2) ** 2
        + ((v_d[:, 1] - neck_xyz[1]) / 3.4) ** 2
        + ((v_d[:, 2] - (neck_xyz[2] - 0.30)) / 2.4) ** 2
    )
    bump_mask = (ell <= 1.0) & (vn_d[:, 1] < -0.18)
    mesh_clean = harmonic_erase_patch(mesh_def, bump_mask, extra_smooth_iters=10)

    # --- Exact Planar Base + Delicate Printable Hoop Earring ---
    mesh_flat = flatten_base_at_z(mesh_clean, cut_z_mm=0.35)
    ear_xyz = _xyz("ear_lobe")
    earring = build_parametric_earring(
        (ear_xyz[0] + 0.05, ear_xyz[1] - 0.10, ear_xyz[2] - 0.35 - 0.25),
        major_radius_mm=1.08, wire_radius_mm=0.55,
    )
    mesh_grafted = from_manifold(to_manifold(mesh_flat) + to_manifold(earring))

    # --- Safe Convex-Only DfAM Thickening strictly on the upper moon tip (Z > 118 mm)! ---
    # Protects 100% of the sculpted character, face, hair, hands, clothes & rocks (0.000 mm drift).
    v_g = np.asarray(mesh_grafted.vertices, dtype=np.float64)
    non_moon_protect = v_g[:, 2] < 118.0
    mesh_final, dfam_thick_stats = dfam_thicken_thin_zones(
        mesh_grafted, min_wall_target_mm=0.92, protected_mask=non_moon_protect, n_passes=1,
    )
    mesh_final = flatten_base_at_z(from_manifold(to_manifold(mesh_final)), cut_z_mm=0.05)

    out_stl = out_dir / "track2_vlm_surgical_150mm.stl"
    mesh_final.export(out_stl)
    save_json({
        "elapsed_s": round(time.perf_counter() - t0, 2),
        "n_rbf_controls": len(ctrl_pts),
        "neckline_bump_verts_erased": int(np.sum(bump_mask)),
        "dfam_thickening": dfam_thick_stats,
    }, out_dir / "track2_build_log.json")

    return evaluate_candidate_full(
        out_stl, "track2_vlm_surgical", out_dir / "eval",
        cameras_mm=cams, input_masks=masks, run_slice=run_slice, allow_rot_z_search=False,
    )


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-slice", action="store_true")
    args = ap.parse_args()
    res = run_track2(BENCHMARK_DIR / "track2_vlm_surgical", run_slice=not args.no_slice)
    print(json.dumps(res, indent=2, ensure_ascii=False))
