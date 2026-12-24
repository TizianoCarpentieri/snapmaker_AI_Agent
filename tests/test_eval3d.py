from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from PIL import Image
import pytest
import trimesh

from u1tools import cli, eval3d


def test_pinhole_1_over_z_interpolation_matches_exact_ray_plane():
    """Verify perspective-correct 1/z depth interpolation on a strongly tilted large plane.

    Linear screen-space interpolation of z would err by >2 mm at the center of this plane;
    exact 1/z interpolation must match analytical ray-plane intersection to < 1e-3 mm.
    """
    # Large slanted quad spanning depth d from ~18 mm to ~62 mm in a wide-angle 70 deg camera.
    verts = np.array([
        [-22.0, 20.0, -18.0],
        [22.0, -20.0, -18.0],
        [22.0, -20.0, 22.0],
        [-22.0, 20.0, 22.0],
    ], dtype=np.float64)
    # Two large triangles tilted ~42 deg in Y (depth).
    verts = np.array([
        [-24.0, -18.0, -18.0],
        [24.0, 22.0, -18.0],
        [24.0, 22.0, 18.0],
        [-24.0, -18.0, 18.0],
    ], dtype=np.float64)
    faces = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)
    plane_mesh = trimesh.Trimesh(verts, faces, process=False)

    cam = eval3d.make_look_at_camera(
        "slant", eye=(0.0, -42.0, 0.0), target=(0.0, 0.0, 0.0),
        width=160, height=120, hfov_deg=70.0, near=2.0,
    )
    res = eval3d.render_pinhole(plane_mesh, cam, cull_backface=False)
    assert int(res.mask.sum()) > 3000

    # Compute exact analytical ray-plane depth for every rasterized pixel in camera space.
    w2c = cam.world_to_camera
    vc = verts @ w2c[:3, :3].T + w2c[:3, 3]
    n_c = np.cross(vc[1] - vc[0], vc[2] - vc[0])
    n_c /= np.linalg.norm(n_c)
    rhs = float(np.dot(n_c, vc[0]))

    ys, xs = np.where(res.mask)
    rx = ((xs + 0.5) - cam.cx) / cam.fx
    ry = -((ys + 0.5) - cam.cy) / cam.fy
    rz = -np.ones_like(rx)
    # Ray is t * (rx, ry, -1) => depth d = t = rhs / dot(n_c, (rx, ry, -1)).
    denom = n_c[0] * rx + n_c[1] * ry + n_c[2] * rz
    exact_d = rhs / denom
    err = np.abs(res.depth[ys, xs].astype(np.float64) - exact_d)
    assert float(np.max(err)) < 1e-3, f"max perspective depth error {float(np.max(err))}"


def test_near_plane_clipping_handles_triangles_crossing_near_plane():
    box = trimesh.creation.box(extents=[20.0, 40.0, 20.0])  # Y in [-20, 20]
    # Place camera right near the front face so side walls cross d = near cleanly.
    cam = eval3d.make_look_at_camera(
        "close", eye=(0.0, -10.0, 0.0), target=(0.0, 10.0, 0.0),
        width=128, height=128, hfov_deg=65.0, near=2.0,
    )
    res = eval3d.render_pinhole(box, cam, cull_backface=False)
    assert res.mask.any()
    vis_depths = res.depth[res.mask]
    assert np.all(np.isfinite(vis_depths))
    assert float(vis_depths.min()) >= cam.near - 1e-3


def test_surface_distance_3d_uses_uniform_surface_not_vertices():
    coarse = trimesh.creation.box(extents=[20.0, 20.0, 20.0])
    dense = coarse.subdivide().subdivide().subdivide()
    assert len(coarse.faces) == 12 and len(dense.faces) > 500

    # Identical geometry with vastly different tessellation must yield ~0 mm error (vertex-to-vertex would be ~5 mm).
    same = eval3d.surface_distance_3d(coarse, dense, n_samples=4000, seed=7)
    assert same["sampling"] == "uniform_surface_area"
    assert same["max_is_sampled"] is True
    assert same["global"]["max_mm"] < 1e-5

    # Shift dense box by +2.0 mm in X: uniform surface max distance must detect 2.0 mm accurately.
    shifted = dense.copy().apply_translation([2.0, 0.0, 0.0])
    diff = eval3d.surface_distance_3d(coarse, shifted, n_samples=6000, seed=7)
    assert diff["global"]["max_mm"] == pytest.approx(2.0, abs=0.05)


def test_asymmetric_gear_identity_wrong_pose_and_missing_tooth(tmp_path):
    gear_ref, regions, landmarks = eval3d.build_asymmetric_gear_mesh()
    gear_missing, _, _ = eval3d.build_asymmetric_gear_mesh(missing_tooth_index=0)
    assert gear_ref.is_watertight and gear_missing.is_watertight
    cams = eval3d.default_rig_for_mesh(gear_ref, width=224, height=224)

    # 1. Identical pair must stay within numerical / rasterization error.
    ident = eval3d.evaluate_candidate(
        gear_ref, gear_ref, cams, regions=regions, landmarks_3d=landmarks,
        n_samples_3d=8000, out_dir=tmp_path / "ident", case_id="gear_ident", visibility_scope="public",
    )
    assert ident["single_global_transform_enforced"] is True
    assert ident["summary"]["used"]["contour_max_px"] == 0.0
    assert ident["summary"]["used"]["mean_iou"] == 1.0
    assert ident["summary"]["surface_3d_global"]["max_mm"] < 1e-4
    assert ident["summary"]["defect_detected"] is False
    assert (tmp_path / "ident" / "overlays" / "front_overlay.png").is_file()

    # 2. Wrong pose by 1 tooth pitch (22.5 deg): teeth align but keyway + index hole betray the pose error.
    rot_one_tooth = trimesh.transformations.rotation_matrix(math.radians(22.5), [0.0, 0.0, 1.0])
    wrong = eval3d.evaluate_candidate(
        gear_ref, gear_ref, cams, global_transform=rot_one_tooth, regions=regions, landmarks_3d=landmarks,
        n_samples_3d=8000, case_id="gear_wrong", visibility_scope="public",
    )
    assert wrong["summary"]["defect_detected"] is True
    assert wrong["summary"]["used"]["landmark_visible_max_px"] > 5.0
    assert wrong["surface_3d"]["regions"]["keyway"]["max_mm"] > 2.0
    assert wrong["surface_3d"]["regions"]["index_hole"]["max_mm"] > 2.0

    # 3. Missing tooth defect: global median stays ~0 mm, yet tooth_0 3D + 2D contour + surface visibility catch it.
    missing = eval3d.evaluate_candidate(
        gear_ref, gear_missing, cams, regions=regions, landmarks_3d=landmarks,
        n_samples_3d=10000, case_id="gear_missing", visibility_scope="public",
    )
    assert missing["summary"]["defect_detected"] is True
    assert missing["surface_3d"]["global"]["median_mm"] < 0.05
    assert missing["surface_3d"]["regions"]["tooth_0"]["max_mm"] > 4.5
    assert missing["summary"]["used"]["contour_max_px"] > 4.0
    # At least one view where tooth_0_tip_top is visible on ref must flag cand_missing_surface.
    flagged_missing = any(
        lm["id"] == "tooth_0_tip_top" and lm["cand_missing_surface"]
        for v in missing["views"] for lm in v["landmarks"]["visible"]
    )
    assert flagged_missing


def test_sculpture_face_normalization_occlusions_and_holdout_ambiguity(tmp_path):
    sculp_ref, regions, landmarks = eval3d.build_synthetic_sculpture_mesh()
    sculp_rear_defect, _, _ = eval3d.build_synthetic_sculpture_mesh(rear_bun_scale=0.55)
    assert sculp_ref.is_watertight and sculp_rear_defect.is_watertight

    # Only the front view is in 'used'; rear/sides are 'holdout'.
    cams = eval3d.default_rig_for_mesh(sculp_ref, width=224, height=224, front_only_used=True)
    rep = eval3d.evaluate_candidate(
        sculp_ref, sculp_rear_defect, cams, regions=regions, landmarks_3d=landmarks,
        n_samples_3d=8000, case_id="sculp_holdout", visibility_scope="public",
    )
    front_v = next(v for v in rep["views"] if v["id"] == "front")
    # Front view sees facial landmarks and keeps rear_bun_apex separated in occluded.
    vis_ids = {lm["id"] for lm in front_v["landmarks"]["visible"]}
    occ_ids = {lm["id"] for lm in front_v["landmarks"]["occluded"]}
    assert {"nose_tip", "lips_center"} <= vis_ids
    assert "rear_bun_apex" in occ_ids
    assert front_v["landmarks"]["face_height_px"] is not None and front_v["landmarks"]["face_height_px"] > 10.0

    # Two distinct shapes explain the 'used' front view identically (0 px error!), yet ambiguity + holdout catch it!
    assert rep["summary"]["used"]["contour_max_px"] == 0.0
    assert rep["summary"]["used"]["mean_iou"] == 1.0
    amb = {a["region"]: a for a in rep["ambiguous_regions"]}
    assert "rear_bun" in amb
    dist_ids = {d["view_id"] for d in amb["rear_bun"]["distinguishing_holdout_views"]}
    assert "holdout_rear" in dist_ids

    # Holdout views and 3D rear_bun region catch the defect even though front silhouette is identical.
    assert rep["summary"]["holdout"]["contour_max_px"] > 3.0
    assert rep["surface_3d"]["regions"]["rear_bun"]["max_mm"] > 4.0

    # Nose displacement with global shift checks face_height_px normalization on face landmarks & curves.
    profile_curve = [{"id": "midline", "region": "nose_lips", "points_xyz_mm": [
        [1.0, -20.5, 117.0], [1.0, -29.0, 106.0], [1.0, -25.2, 96.5],
    ]}]
    shifted = trimesh.transformations.translation_matrix([0.0, 0.0, 3.0])
    rep_face = eval3d.evaluate_candidate(
        sculp_ref, sculp_ref, cams[:1], global_transform=shifted, regions=regions,
        landmarks_3d=landmarks, curves_3d=profile_curve, n_samples_3d=4000,
    )
    f_lm = rep_face["views"][0]["landmarks"]
    assert f_lm["face_visible_median_norm_face"] > f_lm["visible_median_norm_subject"]
    assert rep_face["views"][0]["curves"][0]["distance"]["median_norm_face"] > 0.05


def test_p1_camera_manifest_schema_external_mask_and_cli(tmp_path, capsys):
    # CLI synthetic benchmark must pass all 4 P0 acceptance gates.
    code = cli.main(["eval", "benchmark", "-d", str(tmp_path / "bench"), "--size", "160", "--samples-3d", "5000"])
    data = json.loads(capsys.readouterr().out)
    assert code == 0 and data["ok"] is True, data
    assert all(data["checks"].values())

    # Verify P1-ready camera manifest round-trip and external mask_path evaluation via CLI compare.
    gear, regions, lms = eval3d.build_asymmetric_gear_mesh()
    ref_stl, cand_stl = tmp_path / "ref.stl", tmp_path / "cand.stl"
    gear.export(ref_stl)
    gear.export(cand_stl)
    cam = eval3d.make_look_at_camera("front", (0.0, -110.0, 25.0), (0.0, 0.0, 6.0), width=128, height=128)
    mask_png = tmp_path / "front_mask.png"
    r = eval3d.render_pinhole(gear, cam)
    Image.fromarray((r.mask.astype(np.uint8) * 255)).save(mask_png)
    cam.mask_path = mask_png.name

    cam_dict = cam.to_dict()
    assert set(cam_dict["intrinsics"]) >= {"fx", "fy", "cx", "cy", "hfov_rad", "distortion"}
    assert cam_dict["crop_box"] == [0, 0, 128, 128]
    assert cam_dict["split"] == "used"
    cam_reloaded = eval3d.PinholeCamera.from_dict(cam_dict)
    assert np.allclose(cam_reloaded.camera_to_world, cam.camera_to_world)
    assert cam_reloaded.hfov_rad == pytest.approx(cam.hfov_rad)

    manifest = {
        "schema_version": eval3d.SCHEMA_VERSION,
        "camera_convention": eval3d.CAMERA_CONVENTION,
        "world_up_transform": np.eye(4).tolist(),
        "regions": regions,
        "landmarks_3d": lms,
        "views": [cam_dict],
    }
    manifest_path = tmp_path / "cameras.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    code2 = cli.main([
        "eval", "compare", str(ref_stl), str(cand_stl),
        "--cameras", str(manifest_path), "-d", str(tmp_path / "cmp"), "--samples-3d", "4000", "--scope", "public",
    ])
    res2 = json.loads(capsys.readouterr().out)
    assert code2 == 0 and res2["ok"] is True, res2
    assert res2["visibility_scope"] == "public"
    assert res2["summary"]["used"]["contour_max_px"] == 0.0
    assert (tmp_path / "cmp" / "eval_report.json").is_file()


def test_asymmetric_gear_build123d_script_compiles(tmp_path):
    pytest.importorskip("build123d")
    import subprocess
    import sys

    script = Path(__file__).resolve().parents[1] / "examples" / "asymmetric_gear.py"
    good_stl = tmp_path / "gear_cad.stl"
    bad_stl = tmp_path / "gear_cad_missing.stl"
    subprocess.run([sys.executable, str(script), str(good_stl)], check=True, timeout=360)
    subprocess.run([sys.executable, str(script), str(bad_stl), "--missing-tooth", "0"], check=True, timeout=360)
    m_good = trimesh.load_mesh(good_stl)
    m_bad = trimesh.load_mesh(bad_stl)
    assert m_good.is_watertight and m_bad.is_watertight
    expected_xy = 2.0 * 30.0 * math.cos(0.30 * 2.0 * math.pi / 16.0)
    assert m_good.extents == pytest.approx([expected_xy, expected_xy, 12.0], abs=0.05)
    assert m_bad.volume < m_good.volume - 100.0
    # Cross-check build123d CAD STL directly against the procedural gear and through the P0 evaluator.
    proc_good, regions, lms = eval3d.build_asymmetric_gear_mesh()
    cad_vs_proc = eval3d.surface_distance_3d(m_good, proc_good, n_samples=6000)
    assert cad_vs_proc["global"]["p95_mm"] < 0.05
    cams = eval3d.default_rig_for_mesh(m_good, width=160, height=160)
    rep = eval3d.evaluate_candidate(m_good, m_bad, cams, regions=regions, landmarks_3d=lms, n_samples_3d=6000)
    assert rep["summary"]["defect_detected"] is True
    assert rep["surface_3d"]["regions"]["tooth_0"]["max_mm"] > 4.5
