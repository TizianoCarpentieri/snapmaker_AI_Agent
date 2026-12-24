"""Build the verified 3D millimeter blueprint & Pillar B facial scorecard from harness-VLM 2D picks."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from u1tools.mesh import load_mesh
from vlm3d_lab.benchmark import BENCHMARK_DIR, build_mm_cameras
from vlm3d_lab.vlm_grid import (
    compute_facial_ratios,
    raycast_uv_to_mesh,
    save_json,
    triangulate_landmark_set,
)

# 1. Visually read from 4x calibrated grids (exp1_swing_grids/) by the active harness VLM
INPUT_FACE_2D_FRONT: dict[str, list[float]] = {
    "eye_l": [520.0, 408.0],
    "eye_r": [558.0, 408.0],
    "brow_l": [518.0, 398.0],
    "brow_r": [560.0, 398.0],
    "nose_tip": [539.5, 421.5],
    "mouth_center": [539.5, 428.5],
    "mouth_l": [531.0, 428.5],
    "mouth_r": [548.0, 428.5],
    "chin": [539.5, 449.0],
    "jaw_l": [511.0, 434.0],
    "jaw_r": [568.0, 434.0],
    "earring": [572.0, 434.0],
    "hair_crown": [538.0, 342.0],
    "hair_part": [553.0, 355.0],
    "neckline_center": [539.5, 509.5],
}

RODIN_FACE_2D_FRONT: dict[str, list[float]] = {
    "eye_l": [528.0, 408.0],
    "eye_r": [566.5, 408.0],
    "brow_l": [526.0, 398.0],
    "brow_r": [568.0, 398.0],
    "nose_tip": [546.5, 417.0],
    "mouth_center": [546.5, 426.0],
    "mouth_l": [542.0, 428.0],
    "mouth_r": [551.0, 428.0],
    "chin": [546.5, 450.0],
    "jaw_l": [518.0, 438.0],
    "jaw_r": [574.0, 438.0],
    "earring": None,  # Missing in Rodin!
    "hair_crown": [546.0, 349.0],
    "hair_part": [560.0, 360.0],
    "neckline_center": [543.5, 506.0],  # Spurious bump center
}

P1P2_FACE_2D_FRONT: dict[str, list[float]] = {
    "eye_l": [518.5, 410.0],
    "eye_r": [558.5, 410.0],
    "brow_l": [517.0, 400.0],
    "brow_r": [560.0, 400.0],
    "nose_tip": [538.5, 424.0],
    "mouth_center": [538.5, 431.5],
    "mouth_l": [530.0, 431.5],
    "mouth_r": [547.0, 431.5],
    "chin": [538.5, 452.0],
    "jaw_l": [511.0, 436.0],
    "jaw_r": [567.0, 436.0],
    "earring": [572.5, 436.0],
    "hair_crown": [535.0, 343.0],
    "hair_part": [546.0, 355.0],
    "neckline_center": [538.5, 511.5],
}

# Multi-view 2D structural + facial landmarks from calibrated turnaround grids -> metric 3D blueprint
INPUT_BLUEPRINT_2D: dict[str, dict[str, list[float]]] = {
    # Facial & head landmarks
    "nose_tip": {"front": [539.5, 421.5], "left": [423.5, 415.0], "right": [651.5, 409.5]},
    "mouth_center": {"front": [539.5, 428.5], "left": [421.5, 425.0], "right": [653.5, 421.5]},
    "chin": {"front": [539.5, 449.0], "left": [421.5, 443.5], "right": [653.5, 438.5]},
    "eye_l_center": {"front": [520.0, 408.0], "left": [397.0, 405.0]},
    "eye_r_center": {"front": [558.0, 408.0], "right": [675.0, 402.0]},
    "earring_hoop": {"front": [572.0, 434.0], "right": [694.5, 436.0]},
    "hair_crown_top": {"front": [538.0, 342.0], "left": [363.0, 344.0], "right": [705.0, 344.0]},
    "hair_back_max": {"left": [305.0, 412.0], "right": [773.0, 395.0]},
    # Plinth / Base box corners
    "base_front_left_bot": {"front": [357.0, 1004.0], "left": [786.0, 1004.0]},
    "base_front_right_bot": {"front": [717.0, 1004.0], "left": [786.0, 1004.0]},
    "base_rear_left_bot": {"front": [357.0, 1004.0], "left": [288.0, 1004.0]},
    "base_front_left_top": {"front": [357.0, 950.0], "left": [786.0, 950.0]},
    "base_rear_left_top": {"front": [357.0, 950.0], "left": [288.0, 950.0]},
    # Seat board corners (note slight ~4.7 deg forward downward tilt)
    "seat_rear_left_top": {"front": [435.0, 716.0], "left": [440.0, 712.0]},
    "seat_front_left_top": {"front": [435.0, 722.0], "left": [562.0, 722.0]},
    "seat_front_right_top": {"front": [640.0, 722.0], "left": [562.0, 722.0]},
    "seat_front_left_bot": {"front": [435.0, 740.0], "left": [562.0, 740.0]},
    # Left & Right Ropes (3D centerlines from moon wrap -> hands -> seat wrap)
    "rope_top_moon_wrap": {"front": [537.0, 212.0], "left": [780.0, 212.0]},
    "rope_left_top": {"front": [505.0, 224.0], "left": [773.0, 224.0]},
    "rope_right_top": {"front": [570.0, 224.0], "left": [773.0, 224.0]},
    "rope_left_hand": {"front": [457.0, 505.0], "left": [585.0, 495.0]},
    "rope_right_hand": {"front": [618.0, 505.0], "left": [595.0, 455.0]},
    "rope_left_seat_bend": {"front": [425.0, 748.0], "left": [503.0, 755.0]},
    "rope_right_seat_bend": {"front": [650.0, 748.0], "left": [503.0, 755.0]},
    # Crescent moon key points
    "moon_top_tip": {"front": [537.0, 70.0], "left": [789.0, 71.0]},
    "moon_outer_bulge": {"front": [537.0, 165.0], "left": [899.0, 165.0]},
    "moon_bottom": {"front": [537.0, 270.0], "left": [800.0, 270.0]},
    "moon_inner_horn": {"front": [537.0, 166.0], "left": [714.0, 166.0]},
}


def facial_ratio_error_summary(ref: dict[str, float | None], cand: dict[str, float | None]) -> dict[str, Any]:
    keys = [
        "ratio_eye_nose_over_eye_chin",
        "ratio_eye_mouth_over_eye_chin",
        "ratio_nose_mouth_over_eye_chin",
        "ratio_inter_eye_over_eye_chin",
        "ratio_mouth_width_over_inter_eye",
    ]
    diffs = {}
    abs_errs = []
    for k in keys:
        rv, cv = ref.get(k), cand.get(k)
        if rv is not None and cv is not None:
            d = round(cv - rv, 4)
            diffs[k] = {"ref": rv, "cand": cv, "delta": d, "abs_err_pct": round(abs(d) / max(abs(rv), 1e-6) * 100.0, 2)}
            abs_errs.append(abs(d))
    return {
        "per_ratio": diffs,
        "mean_abs_ratio_err": round(float(np.mean(abs_errs)), 4) if abs_errs else None,
        "max_abs_ratio_err": round(float(np.max(abs_errs)), 4) if abs_errs else None,
    }


def main() -> None:
    cams = build_mm_cameras(150.0)
    tri = triangulate_landmark_set(cams, INPUT_BLUEPRINT_2D, reproj_warn_px=6.0)

    # Pillar B facial ratios comparison
    r_ref = compute_facial_ratios(INPUT_FACE_2D_FRONT)
    r_rodin = compute_facial_ratios({k: v for k, v in RODIN_FACE_2D_FRONT.items() if v is not None})
    r_p1p2 = compute_facial_ratios({k: v for k, v in P1P2_FACE_2D_FRONT.items() if v is not None})

    pillar_b = {
        "reference": {**r_ref, "earring_present": True, "neckline_clean": True},
        "baseline_rodin": {
            **r_rodin,
            "earring_present": False,
            "neckline_clean": False,
            "vs_reference": facial_ratio_error_summary(r_ref, r_rodin),
        },
        "baseline_p1p2": {
            **r_p1p2,
            "earring_present": True,
            "neckline_clean": True,
            "vs_reference": facial_ratio_error_summary(r_ref, r_p1p2),
        },
    }

    # Ray-cast Rodin's facial landmarks + neckline artifact onto aligned Rodin mesh -> exact 3D mm anchors!
    rodin_mesh = load_mesh(BENCHMARK_DIR / "eval_baseline_rodin" / "baseline_rodin_150mm_aligned.stl")
    rodin_uvs = {k: tuple(v) for k, v in RODIN_FACE_2D_FRONT.items() if v is not None}
    rodin_uvs["ear_lobe_target"] = (578.0, 434.0)
    rodin_ray = raycast_uv_to_mesh(rodin_mesh, cams["front"], rodin_uvs)

    # Also ray-cast target facial landmarks onto Rodin's depth plane to compute exact 3D surgical deltas (Δp_i)
    # Using Rodin's head lateral offset dx = eye_mid_rodin - eye_mid_input so we fix INTERNAL proportions
    # without shearing the neck/hair!
    eye_mid_ref = 0.5 * (np.array(INPUT_FACE_2D_FRONT["eye_l"]) + np.array(INPUT_FACE_2D_FRONT["eye_r"]))
    eye_mid_rod = 0.5 * (np.array(RODIN_FACE_2D_FRONT["eye_l"]) + np.array(RODIN_FACE_2D_FRONT["eye_r"]))
    head_shift_uv = eye_mid_rod - eye_mid_ref  # (~ +8.25 px in X, 0 px in Y)

    surgical_targets_uv = {}
    for k in ("eye_l", "eye_r", "brow_l", "brow_r", "nose_tip", "mouth_center", "mouth_l", "mouth_r", "chin", "jaw_l", "jaw_r", "earring"):
        ref_uv = np.array(INPUT_FACE_2D_FRONT[k], dtype=np.float64)
        surgical_targets_uv[k] = (float(ref_uv[0] + head_shift_uv[0]), float(ref_uv[1] + head_shift_uv[1]))

    out = {
        "blueprint_3d": tri,
        "pillar_b_facial_scorecard": pillar_b,
        "rodin_surface_anchors_3d": rodin_ray,
        "rodin_head_shift_uv": [round(float(x), 2) for x in head_shift_uv],
        "rodin_surgical_targets_uv": {k: [round(v[0], 2), round(v[1], 2)] for k, v in surgical_targets_uv.items()},
    }
    save_json(out, BENCHMARK_DIR / "exp1_swing_grids" / "blueprint_and_pillar_b.json")
    print(json.dumps({
        "pillar_b_rodin_mean_ratio_err": pillar_b["baseline_rodin"]["vs_reference"]["mean_abs_ratio_err"],
        "pillar_b_p1p2_mean_ratio_err": pillar_b["baseline_p1p2"]["vs_reference"]["mean_abs_ratio_err"],
        "pillar_b_rodin_ratios": pillar_b["baseline_rodin"]["vs_reference"]["per_ratio"],
        "pillar_b_p1p2_ratios": pillar_b["baseline_p1p2"]["vs_reference"]["per_ratio"],
        "triangulation_warnings": tri["warnings"],
        "key_3d_coords": {
            k: tri["landmarks_3d"][k]["xyz_mm"]
            for k in ("nose_tip", "mouth_center", "chin", "earring_hoop", "base_front_left_bot", "base_front_right_bot", "base_rear_left_bot", "base_front_left_top", "seat_front_left_top", "seat_rear_left_top", "moon_top_tip", "moon_outer_bulge", "moon_bottom", "moon_inner_horn")
        },
        "rodin_neckline_artifact_3d": rodin_ray["neckline_center"]["xyz_mm"],
        "rodin_ear_lobe_3d": rodin_ray["ear_lobe_target"]["xyz_mm"],
    }, indent=2))


if __name__ == "__main__":
    main()
