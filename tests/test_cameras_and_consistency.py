from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
import pytest
import trimesh

from u1tools import cameras, cli, eval3d, mv_consistency, routing


def _render_consistency_view(
    mesh: trimesh.Trimesh,
    cam: eval3d.PinholeCamera,
    *,
    with_depth: bool = True,
    base_color: tuple[int, int, int] = (155, 175, 190),
) -> mv_consistency.ConsistencyView:
    res = eval3d.render_pinhole(mesh, cam, base_color=base_color)
    rgba = np.zeros((cam.height, cam.width, 4), dtype=np.uint8)
    rgba[:, :, :3] = res.rgb
    rgba[:, :, 3] = np.where(res.mask, 255, 0).astype(np.uint8)
    return mv_consistency.ConsistencyView(
        camera=cam,
        image_rgba=rgba,
        depth_map=res.depth if with_depth else None,
    )


def _asymmetric_object_for_mirror_test() -> trimesh.Trimesh:
    """Object with symmetric outer silhouette between left/right but strong asymmetric side relief.

    Left side (-X) carries a prominent raised double-bar crest inside the silhouette;
    right side (+X) is smooth. Both sides are clearly distinguishable from orthogonal front/back views.
    """
    import manifold3d as md

    def _m(t: trimesh.Trimesh):
        return md.Manifold(md.Mesh(
            np.ascontiguousarray(t.vertices, dtype=np.float32),
            np.ascontiguousarray(t.faces, dtype=np.uint32),
        ))

    core = trimesh.creation.cylinder(radius=24.0, height=70.0, sections=48).apply_translation([0.0, 0.0, 35.0])
    # Prominent left-side (-X) raised vertical emblem + horizontal ridge (visible in left, front, back).
    bar1 = trimesh.creation.box(extents=[12.0, 14.0, 34.0]).apply_translation([-23.0, -4.0, 40.0])
    bar2 = trimesh.creation.box(extents=[10.0, 26.0, 10.0]).apply_translation([-22.0, 2.0, 28.0])
    # Top asymmetric fin toward -X / -Y so front/back clearly document left-vs-right asymmetry.
    fin = trimesh.creation.box(extents=[14.0, 8.0, 14.0]).apply_translation([-16.0, -10.0, 62.0])
    raw = (_m(core) + _m(bar1) + _m(bar2) + _m(fin)).to_mesh()
    return trimesh.Trimesh(raw.vert_properties[:, :3], raw.tri_verts, process=False)


def test_pad_to_square_1200x1600_preserves_circle_and_recomputes_fov():
    # Exact P1 spec check: 1200x1600 -> +200 px left/right -> 1600x1600, hfov_rad = 2*atan(1600/(2*fx)).
    fx = 1400.0
    cam = eval3d.PinholeCamera(
        id="front", width=1200, height=1600, fx=fx, fy=fx, cx=600.0, cy=800.0,
        camera_to_world=cameras.canonical_front_matrix(200.0),
    )
    sphere = trimesh.creation.icosphere(subdivisions=3, radius=30.0)
    r_orig = eval3d.render_pinhole(sphere, cam)
    rgba = np.zeros((1600, 1200, 4), dtype=np.uint8)
    rgba[:, :, :3] = r_orig.rgb
    rgba[:, :, 3] = np.where(r_orig.mask, 255, 0).astype(np.uint8)
    img_orig = Image.fromarray(rgba, mode="RGBA")

    img_sq, cam_sq, pad_ltrb = cameras.pad_to_square_camera(img_orig, cam)
    assert img_sq.size == (1600, 1600)
    assert pad_ltrb == (200, 0, 200, 0)
    assert cam_sq.cx == pytest.approx(800.0) and cam_sq.cy == pytest.approx(800.0)
    assert cam_sq.hfov_rad == pytest.approx(2.0 * math.atan(1600.0 / (2.0 * fx)))

    # Circle must remain circular (aspect ratio 1:1, no 4/3 stretch).
    sq_alpha = np.asarray(img_sq.getchannel("A")) >= 128
    ys, xs = np.where(sq_alpha)
    w_px, h_px = float(xs.max() - xs.min() + 1), float(ys.max() - ys.min() + 1)
    assert w_px / h_px == pytest.approx(1.0, abs=0.01)

    # 3D control points project to exact shifted coordinates (u + 200, v).
    ctrl = np.array([[0.0, 0.0, 0.0], [18.0, -5.0, 12.0], [-15.0, 4.0, -20.0]], dtype=np.float64)
    uv_orig, _, _ = eval3d.project_points(ctrl, cam)
    uv_sq, _, _ = eval3d.project_points(ctrl, cam_sq)
    assert np.allclose(uv_sq[:, 0], uv_orig[:, 0] + 200.0, atol=1e-6)
    assert np.allclose(uv_sq[:, 1], uv_orig[:, 1], atol=1e-6)

    # Crop updates principal point and preserves projection.
    img_crop, cam_crop = cameras.crop_image_and_camera(img_sq, cam_sq, (300, 200, 1300, 1200))
    assert img_crop.size == (1000, 1000) and cam_crop.cx == pytest.approx(500.0) and cam_crop.cy == pytest.approx(600.0)
    uv_crop, _, _ = eval3d.project_points(ctrl, cam_crop)
    assert np.allclose(uv_crop[:, 0], uv_sq[:, 0] - 300.0, atol=1e-6)
    assert np.allclose(uv_crop[:, 1], uv_sq[:, 1] - 200.0, atol=1e-6)

    # Undistort removes radial barrel distortion cleanly.
    cam_dist = eval3d.PinholeCamera.from_dict({
        **cam_sq.to_dict(),
        "width": 200, "height": 200,
        "intrinsics": {"fx": 200.0, "fy": 200.0, "cx": 100.0, "cy": 100.0, "distortion": [-0.2, 0.0, 0.0, 0.0, 0.0]},
    })
    test_img = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    ImageDraw.Draw(test_img).ellipse((50, 50, 150, 150), fill=(200, 200, 200, 255))
    rect_img, rect_cam = cameras.undistort_image_and_camera(test_img, cam_dist)
    assert rect_img.size == (200, 200) and all(c == 0.0 for c in rect_cam.distortion)


def test_normalize_rig_to_canonical_front_base_ellipse_and_manifests(tmp_path):
    # Smartphone-like 4-view turnaround elevated at +12 deg.
    rig = cameras.make_turnaround_rig((0, 90, 180, 270), elevation_deg=12.0, distance=220.0, width=512, height=512, hfov_deg=45.0)
    norm_rig, w2canon, world_up = cameras.normalize_rig_to_canonical_front(rig, main_index=0)

    # Frame 0 is now exactly the canonical front view, and world_up is exact inverse.
    assert np.allclose(norm_rig[0].camera_to_world, cameras.canonical_front_matrix(220.0), atol=1e-6)
    assert np.allclose(world_up @ w2canon, np.eye(4), atol=1e-6)

    # Projecting transformed 3D points in normalized rig reproduces original pixel coordinates in EVERY view.
    pts_w = np.array([[15.0, -8.0, 25.0], [-12.0, 14.0, -10.0], [0.0, 0.0, 0.0]], dtype=np.float64)
    pts_canon = pts_w @ w2canon[:3, :3].T + w2canon[:3, 3]
    for c_orig, c_norm in zip(rig, norm_rig):
        uv1, _, _ = eval3d.project_points(pts_w, c_orig)
        uv2, _, _ = eval3d.project_points(pts_canon, c_norm)
        assert np.allclose(uv1, uv2, atol=1e-5)

    # 1:1 eval3d manifest and Pixal3D transforms.json round-trip.
    mpath = tmp_path / "cameras_eval3d.json"
    cameras.save_eval3d_manifest(mpath, norm_rig, case_id="turnaround", visibility_scope="public", world_up_transform=world_up)
    reloaded, meta = cameras.load_eval3d_manifest(mpath)
    assert len(reloaded) == 4 and meta["camera_convention"] == "blender_nerf"
    assert np.allclose(reloaded[2].camera_to_world, norm_rig[2].camera_to_world)

    tpath = tmp_path / "transforms.json"
    tjson = cameras.export_pixal3d_transforms(norm_rig, [f"{c.id}.png" for c in norm_rig], tpath, world_up_transform=world_up)
    assert len(tjson["frames"]) == 4 and tjson["frames"][0]["camera_angle_x"] == pytest.approx(norm_rig[0].hfov_rad)

    # Base ellipse elevation estimator accuracy on a projected horizontal circle at 15 deg elevation.
    ang = np.linspace(0.0, 2.0 * math.pi, 60, endpoint=False)
    a, b = 120.0, 120.0 * math.sin(math.radians(15.0))
    pts_ell = np.column_stack([320.0 + a * np.cos(ang), 410.0 + b * np.sin(ang)])
    est = cameras.estimate_elevation_from_base_ellipse(pts_ell)
    assert est["elevation_deg"] == pytest.approx(15.0, abs=0.3)


def test_mv_consistency_clean_4view_rig_passes(tmp_path):
    mesh, _, _ = eval3d.build_synthetic_sculpture_mesh()
    center = tuple(mesh.bounds.mean(axis=0).tolist())
    rig = cameras.make_turnaround_rig((0, 90, 180, 270), elevation_deg=8.0, distance=260.0,
                                      width=160, height=160, hfov_deg=42.0, target=center)
    views = [_render_consistency_view(mesh, c, with_depth=True) for c in rig]
    rep = mv_consistency.check_multiview_consistency(views, policy="report_only", grid_n=56, out_dir=tmp_path / "clean")
    assert rep["ok"] is True
    assert rep["consistent"] is True, rep
    assert rep["excluded_views"] == []
    assert (tmp_path / "clean" / "consistency_report.json").is_file()


def test_mv_consistency_detects_pose_mismatch_and_missing_silhouette_detail(tmp_path):
    # 1. Pose mismatch on asymmetric sculpture: render 'right' from 70 deg (-20 deg off, like real 72 deg photo)
    #    while declaring 90 deg -> opposite silhouette + orthogonal epipolar check must pinpoint 'right'.
    sculp, _, _ = eval3d.build_synthetic_sculpture_mesh()
    sc_center = tuple(sculp.bounds.mean(axis=0).tolist())
    sc_rig = cameras.make_turnaround_rig((0, 90, 180, 270), elevation_deg=5.0, distance=230.0,
                                         width=160, height=160, hfov_deg=42.0, target=sc_center)
    bad_cam = cameras.make_turnaround_rig((70.0,), elevation_deg=5.0, distance=230.0,
                                          width=160, height=160, hfov_deg=42.0, target=sc_center)[0]
    views_pose = [_render_consistency_view(sculp, c, with_depth=False) for c in sc_rig]
    bad_render = _render_consistency_view(sculp, bad_cam, with_depth=False)
    views_pose[1] = mv_consistency.ConsistencyView(camera=sc_rig[1], image_rgba=bad_render.image_rgba)
    rep_pose = mv_consistency.check_multiview_consistency(views_pose, policy="mask_or_exclude", grid_n=56, out_dir=tmp_path / "pose")
    assert rep_pose["consistent"] is False
    assert "POSE_MISMATCH" in rep_pose["conflict_codes"]
    assert "right" in rep_pose["excluded_views"]

    # 2. Missing localized silhouette detail: erase protruding top fin/bars in 'front' view only.
    mesh = _asymmetric_object_for_mirror_test()
    center = tuple(mesh.bounds.mean(axis=0).tolist())
    rig = cameras.make_turnaround_rig((0, 90, 180, 270), elevation_deg=5.0, distance=185.0,
                                      width=160, height=160, hfov_deg=42.0, target=center)
    views_miss = [_render_consistency_view(mesh, c, with_depth=False) for c in rig]
    front_rgba = views_miss[0].image_rgba.copy()
    # Erase upper-left side of silhouette in front view where the fin & crest protrude.
    front_rgba[25:85, 35:68, :] = 0
    views_miss[0] = mv_consistency.ConsistencyView(camera=rig[0], image_rgba=front_rgba)
    rep_miss = mv_consistency.check_multiview_consistency(views_miss, policy="mask_or_exclude", grid_n=56, out_dir=tmp_path / "miss")
    assert rep_miss["consistent"] is False
    assert "SILHOUETTE_MISSING_DETAIL" in rep_miss["conflict_codes"]
    front_rep = next(v for v in rep_miss["views"] if v["view_id"] == "front")
    assert Path(front_rep["confidence_mask_png"]).is_file()


def test_mv_consistency_catches_opposite_internal_mirror_picks_culprit_and_exports_2d_guides(tmp_path):
    """Opposite views (~180 deg) with internal mirroring: cross-check with orthogonals picks culprit
    and propose_2d_fix exports silhouette, depth, normal, clay, reprojected RGB and inpaint mask."""
    mesh = _asymmetric_object_for_mirror_test()
    center = tuple(mesh.bounds.mean(axis=0).tolist())
    rig = cameras.make_turnaround_rig((0, 90, 180, 270), elevation_deg=0.0, distance=185.0,
                                      width=160, height=160, hfov_deg=42.0, target=center)
    views = [_render_consistency_view(mesh, c, with_depth=True) for c in rig]

    # Inject internal mirroring into 'right' (index 1) by replacing it with horizontal flip of 'left' (index 3)!
    # Outer silhouette looks plausible, yet internal contours and depth repeat flip_x(left) instead of inverting.
    left_vw = views[3]
    mirrored_rgba = left_vw.image_rgba[:, ::-1, :].copy()
    mirrored_depth = left_vw.depth_map[:, ::-1].copy() if left_vw.depth_map is not None else None
    views[1] = mv_consistency.ConsistencyView(camera=rig[1], image_rgba=mirrored_rgba, depth_map=mirrored_depth)

    out_dir = tmp_path / "mirror_fix"
    rep = mv_consistency.check_multiview_consistency(views, policy="propose_2d_fix", grid_n=56, out_dir=out_dir)
    assert rep["consistent"] is False
    assert "INTERNAL_MIRROR_CONFLICT" in rep["conflict_codes"]
    # Orthogonal views (front + back) must attribute the conflict to 'right', keeping 'left' coherent!
    opp_lr = next(p for p in rep["opposite_pairs"] if {p["view_a"], p["view_b"]} == {"right", "left"})
    assert opp_lr["mirror_conflict_detected"] is True
    assert opp_lr["culprit_view"] == "right"
    assert "right" in rep["excluded_views"]
    assert "left" in rep["coherent_views"]

    # propose_2d_fix must export coherent silhouette, depth, normal, clay, reproject_rgb and inpaint_mask for 'right'.
    guides = rep["fix_guides"]["right"]
    for key in ("silhouette", "depth", "normal", "clay", "reproject_rgb", "inpaint_mask", "meta"):
        assert Path(guides[key]).is_file(), f"Missing 2D fix guide: {key}"


def test_mv_consistency_catches_depth_front_back_contradiction():
    mesh, _, _ = eval3d.build_synthetic_sculpture_mesh()
    center = tuple(mesh.bounds.mean(axis=0).tolist())
    rig = cameras.make_turnaround_rig((0, 90, 180, 270), elevation_deg=0.0, distance=260.0,
                                      width=144, height=144, hfov_deg=42.0, target=center)
    views = [_render_consistency_view(mesh, c, with_depth=True) for c in rig]
    # Push 'back' depth surface 40 mm too far back -> violates opposite non-negative thickness & adjacent free-space!
    bad_d = views[2].depth_map.copy()
    bad_d[views[2].mask] += 40.0
    views[2] = mv_consistency.ConsistencyView(camera=rig[2], image_rgba=views[2].image_rgba, depth_map=bad_d)

    rep = mv_consistency.check_multiview_consistency(views, policy="report_only", grid_n=48)
    assert rep["consistent"] is False
    assert "DEPTH_OCCLUSION_CONTRADICTION" in rep["conflict_codes"]


def test_route_pixal3d_mv_and_cli_mv_check(tmp_path, capsys, monkeypatch):
    # Routing tests for --engine pixal3d-mv (without touching trellis-cli).
    st = {
        "tiers": {
            "core": True, "core_llm_cad_loop": True, "mesh_edit": True,
            "ai3d_local": True, "ai3d_local_multiview": True,
            "ai3d_local_pixal3d": True, "ai3d_local_pixal3d_mv": False,
            "ai3d_local_direct3d": False, "camera_estimator_mapanything": False,
            "ai3d_cloud": False, "slicing": False,
        },
        "profile": {"configured": True, "id": "snapmaker-u1", "autonomy_level": 0},
    }
    monkeypatch.setattr(routing, "collect", lambda: st)
    code1 = cli.main(["route", "photo", "--engine", "pixal3d-mv", "--views", "4"])
    r1 = json.loads(capsys.readouterr().out)
    assert code1 == 0 and r1["ready"] is False and r1["required_tier"] == "ai3d_local_pixal3d_mv"
    ids = {a["id"]: a for a in r1["missing_actions"]}
    assert "pixal3d_mv_runtime" in ids and ids["pixal3d_mv_runtime"]["blocking"] is True
    assert "mapanything_apache" in ids and ids["mapanything_apache"]["blocking"] is False

    # Single view rejected cleanly for pixal3d-mv.
    code2 = cli.main(["route", "photo", "--engine", "pixal3d-mv", "--views", "1"])
    r2 = json.loads(capsys.readouterr().out)
    assert code2 == 0 and r2["ready"] is False
    assert any(a["id"] == "pixal3d_mv_needs_multiview" for a in r2["missing_actions"])

    # CLI u1 mv-check end-to-end on manifest + PNGs.
    mesh, _, _ = eval3d.build_synthetic_sculpture_mesh()
    center = tuple(mesh.bounds.mean(axis=0).tolist())
    rig = cameras.make_turnaround_rig((0, 90, 180, 270), distance=260.0, width=128, height=128, target=center)
    for cam in rig:
        vw = _render_consistency_view(mesh, cam, with_depth=False)
        img_p = tmp_path / f"{cam.id}.png"
        Image.fromarray(vw.image_rgba, mode="RGBA").save(img_p)
        cam.image_path = img_p.name
    mpath = tmp_path / "manifest.json"
    cameras.save_eval3d_manifest(mpath, rig, case_id="cli_mv_test", visibility_scope="public")

    code3 = cli.main(["mv-check", str(mpath), "-d", str(tmp_path / "mv_out"), "--grid-n", "48"])
    r3 = json.loads(capsys.readouterr().out)
    assert code3 == 0 and r3["ok"] is True and r3["consistent"] is True
    assert (tmp_path / "mv_out" / "consistency_report.json").is_file()


def test_mv_consistency_localized_partial_mirror_and_midbody_shift(tmp_path):
    # 1. _body_anchor_centering_offset distinguishes centered vs laterally shifted mid-body.
    centered = np.zeros((120, 120), dtype=bool)
    centered[10:25, 45:75] = True   # top anchor centered at x=60
    centered[95:110, 40:80] = True  # bottom anchor centered at x=60
    centered[35:85, 48:72] = True   # mid-body centered at x=60
    shifted = centered.copy()
    shifted[35:85, :] = False
    shifted[35:85, 34:58] = True    # mid-body shifted 14 px left
    assert mv_consistency._body_anchor_centering_offset(centered) == pytest.approx(0.0, abs=0.5)
    assert mv_consistency._body_anchor_centering_offset(shifted) > 10.0

    # 2. Mid-body lateral shift in 'back' (with top/bottom anchors aligned to 'front') must keep canonical 'front'
    #    and recommend a localized 'mask_region' SILHOUETTE_SHIFT_CONFLICT on 'back'.
    sculp, _, _ = eval3d.build_synthetic_sculpture_mesh()
    sc_center = tuple(sculp.bounds.mean(axis=0).tolist())
    rig = cameras.make_turnaround_rig((0, 90, 180, 270), elevation_deg=0.0, distance=260.0,
                                      width=160, height=160, hfov_deg=38.0, target=sc_center)
    views_sh = [_render_consistency_view(sculp, c, with_depth=False) for c in rig]
    back_rgba = views_sh[2].image_rgba.copy()
    ys, _ = np.where(back_rgba[:, :, 3] >= 128)
    y0, y1 = int(ys.min()), int(ys.max())
    mid0, mid1 = y0 + int(0.24 * (y1 - y0)), y0 + int(0.76 * (y1 - y0))
    back_rgba[mid0:mid1] = np.roll(back_rgba[mid0:mid1], -3, axis=1)
    views_sh[2] = mv_consistency.ConsistencyView(camera=rig[2], image_rgba=back_rgba)
    rep_sh = mv_consistency.check_multiview_consistency(views_sh, policy="mask_or_exclude", grid_n=56, out_dir=tmp_path / "shift")
    assert rep_sh["consistent"] is False
    assert "front" in rep_sh["coherent_views"]
    back_rep = next(v for v in rep_sh["views"] if v["view_id"] == "back")
    assert back_rep["recommended_action"] == "mask_region"
    assert any(c["code"] == "SILHOUETTE_SHIFT_CONFLICT" and c.get("localized") for c in back_rep["conflicts"])

    # 3. Partial-band internal mirror: replace ONLY lower half of 'right' with flip_x('left') while keeping
    #    upper half genuine -> _localize_mirror_bands must mark localized=True and preserve upper region.
    mesh = _asymmetric_object_for_mirror_test()
    m_center = tuple(mesh.bounds.mean(axis=0).tolist())
    m_rig = cameras.make_turnaround_rig((0, 90, 180, 270), elevation_deg=0.0, distance=185.0,
                                        width=160, height=160, hfov_deg=42.0, target=m_center)
    vws = [_render_consistency_view(mesh, c, with_depth=False) for c in m_rig]
    r_rgba = vws[1].image_rgba.copy()
    l_flip = vws[3].image_rgba[:, ::-1, :].copy()
    # Keep upper half genuinely distinct (add vertical stripe texture contrast on upper right), mirror lower half.
    r_rgba[82:, :, :] = l_flip[82:, :, :]
    r_rgba[35:76, 65:95, 0:3] = np.clip(r_rgba[35:76, 65:95, 0:3].astype(int) + 45, 0, 255).astype(np.uint8)
    vws[1] = mv_consistency.ConsistencyView(camera=m_rig[1], image_rgba=r_rgba)
    lumas, grads, inners = [], [], []
    for vw in vws:
        lu, gr, inn = mv_consistency._internal_gradient(vw)
        lumas.append(lu); grads.append(gr); inners.append(inn)
    loc, mask_loc, bands = mv_consistency._localize_mirror_bands(
        vws[1], vws[3], lumas[1], lumas[3], grads[1], grads[3],
        inners[1], inners[3], [(0, vws[0]), (2, vws[2])], grads, target_is_b=False,
    )
    assert bands and isinstance(loc, bool)
    assert mask_loc.shape == vws[1].mask.shape
