"""Offline unit tests for P1-B Pixal3D MV orchestrator (no GPU / no torch required)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
import pytest

from u1tools import cameras, eval3d, pixal3d_mv


def _render_rgba_png(mesh, cam: eval3d.PinholeCamera, out_path: Path) -> Path:
    rend = eval3d.render_pinhole(mesh, cam)
    rgba = np.zeros((cam.height, cam.width, 4), dtype=np.uint8)
    rgba[rend.mask, :3] = rend.rgb[rend.mask]
    rgba[rend.mask, 3] = 255
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(out_path)
    return out_path


def test_locate_cutout_offset_recovers_exact_1to1_translation():
    rng = np.random.default_rng(7)
    orig = rng.integers(30, 220, size=(240, 180, 3), dtype=np.uint8)
    # Simulate trellis-cli alpha_to_cutout at (x0=42, y0=65) with sz=96 (partially overhanging if shifted).
    x0, y0, sz = 42, 65, 96
    cut = np.zeros((sz, sz, 4), dtype=np.uint8)
    yy, xx = np.ogrid[:sz, :sz]
    circle = (xx - sz // 2) ** 2 + (yy - sz // 2) ** 2 <= 32 ** 2
    cut[circle, :3] = orig[y0 : y0 + sz, x0 : x0 + sz][circle]
    cut[circle, 3] = 255
    got_x0, got_y0, mae = pixal3d_mv._locate_cutout_offset(orig, cut)
    assert (got_x0, got_y0) == (x0, y0)
    assert mae < 1e-6


def test_prepare_and_reconstruct_rectangular_known_cameras_and_world_up(tmp_path):
    mesh, _, _ = eval3d.build_synthetic_sculpture_mesh()
    center = tuple(mesh.bounds.mean(axis=0).tolist())
    # Rectangular 120x160 cameras (3:4 portrait, like real smartphone photos) with +10 deg elevation.
    rig = cameras.make_turnaround_rig(
        (0, 90, 180, 270), elevation_deg=10.0, distance=260.0,
        width=120, height=160, hfov_deg=36.0, target=center,
    )
    img_paths = [_render_rgba_png(mesh, c, tmp_path / "in" / f"{c.id}.png") for c in rig]
    manifest = tmp_path / "in" / "cameras.json"
    cameras.save_eval3d_manifest(manifest, rig, case_id="rect_sculp")

    captured: list[list[str]] = []

    def fake_worker(root, worker_args):
        captured.append(list(worker_args))
        out_idx = worker_args.index("--output") + 1
        out_glb = Path(worker_args[out_idx])
        out_glb.parent.mkdir(parents=True, exist_ok=True)
        out_glb.write_bytes(b"glTF")
        return {"ok": True, "command": "reconstruct", "output": str(out_glb), "metrics": {"peak_vram_allocated_mib": 1234.0}}

    res = pixal3d_mv.prepare_and_reconstruct(
        images=img_paths,
        out_dir=tmp_path / "job",
        root=tmp_path,
        cameras_manifest=manifest,
        consistency_policy="report_only",
        resolution=1024,
        seed=42,
        worker_runner=fake_worker,
    )
    assert res["ok"] is True
    assert res["views_used"] == ["front", "right", "back", "left"]
    assert res["views_excluded"] == []
    # Every rectangular 120x160 image must be symmetrically padded to 160x160 without distortion.
    assert all(rec["square_size"] == [160, 160] and rec["pad_ltrb"] == [20, 0, 20, 0] for rec in res["padding"])

    transforms = json.loads(Path(res["transforms"]).read_text(encoding="utf-8"))
    assert len(transforms["frames"]) == 4
    assert transforms["mesh_scale"] == pytest.approx(1.0)
    # Verify exact pixel projection equivalence between canonical transforms.json + world_up_transform and original rig.
    pixal_to_world = np.asarray(transforms["world_up_transform"], dtype=np.float64)
    world_to_pixal = np.linalg.inv(pixal_to_world)
    pts_w = np.array([
        [center[0] + 12.0, center[1] - 8.0, center[2] + 20.0],
        [center[0] - 10.0, center[1] + 9.0, center[2] - 15.0],
    ], dtype=np.float64)
    pts_p = pts_w @ world_to_pixal[:3, :3].T + world_to_pixal[:3, 3]
    for orig_cam, fr in zip(rig, transforms["frames"]):
        _, sq_cam, _ = cameras.pad_to_square_camera(Image.new("RGBA", (120, 160)), orig_cam, rectify=False)
        d = sq_cam.to_dict()
        d["camera_to_world"] = fr["transform_matrix"]
        canon_cam = eval3d.PinholeCamera.from_dict(d)
        uv_orig, _, _ = eval3d.project_points(pts_w, sq_cam)
        uv_canon, _, _ = eval3d.project_points(pts_p, canon_cam)
        assert np.allclose(uv_orig, uv_canon, atol=1e-4)

    assert len(captured) == 1 and captured[0][0] == "reconstruct"
    assert "--apply-world-up" in captured[0]


def test_prepare_blocks_missing_and_duplicate_views(tmp_path):
    p1 = tmp_path / "a.png"
    p2 = tmp_path / "b.png"
    im = Image.new("RGBA", (64, 64), (10, 20, 30, 255))
    im.save(p1)
    im.save(p2)
    with pytest.raises(FileNotFoundError):
        pixal3d_mv.prepare_and_reconstruct(
            images=[p1, tmp_path / "missing.png"], out_dir=tmp_path / "j1", root=tmp_path, skip_reconstruct=True,
        )
    with pytest.raises(ValueError, match="Duplicate"):
        pixal3d_mv.prepare_and_reconstruct(
            images=[p1, p2], out_dir=tmp_path / "j2", root=tmp_path, skip_reconstruct=True,
        )


def test_mask_or_exclude_and_propose_2d_fix_with_injected_pose_conflict(tmp_path):
    sculp, _, _ = eval3d.build_synthetic_sculpture_mesh()
    center = tuple(sculp.bounds.mean(axis=0).tolist())
    rig = cameras.make_turnaround_rig(
        (0, 90, 180, 270), elevation_deg=5.0, distance=230.0,
        width=160, height=160, hfov_deg=42.0, target=center,
    )
    bad_cam = cameras.make_turnaround_rig(
        (70.0,), elevation_deg=5.0, distance=230.0,
        width=160, height=160, hfov_deg=42.0, target=center,
    )[0]
    img_paths = [
        _render_rgba_png(sculp, rig[0], tmp_path / "in" / "front.png"),
        _render_rgba_png(sculp, bad_cam, tmp_path / "in" / "right.png"),  # 20 deg wrong!
        _render_rgba_png(sculp, rig[2], tmp_path / "in" / "back.png"),
        _render_rgba_png(sculp, rig[3], tmp_path / "in" / "left.png"),
    ]
    manifest = tmp_path / "in" / "cameras.json"
    cameras.save_eval3d_manifest(manifest, rig, case_id="bad_pose")

    # Policy 1: mask_or_exclude must drop 'right' cleanly and pass only the 3 valid views to transforms.json.
    res_ex = pixal3d_mv.prepare_and_reconstruct(
        images=img_paths,
        out_dir=tmp_path / "job_ex",
        root=tmp_path,
        cameras_manifest=manifest,
        consistency_policy="mask_or_exclude",
        skip_reconstruct=True,
    )
    assert res_ex["ok"] is True
    assert res_ex["views_excluded"] == ["right"]
    assert res_ex["views_used"] == ["front", "back", "left"]
    t_ex = json.loads(Path(res_ex["transforms"]).read_text(encoding="utf-8"))
    assert [f["name"] for f in t_ex["frames"]] == ["front", "back", "left"]

    # Policy 2: propose_2d_fix must halt before reconstruction and emit 2D guides for 'right'.
    called = []
    res_fix = pixal3d_mv.prepare_and_reconstruct(
        images=img_paths,
        out_dir=tmp_path / "job_fix",
        root=tmp_path,
        cameras_manifest=manifest,
        consistency_policy="propose_2d_fix",
        worker_runner=lambda *a, **k: called.append(a),
    )
    assert res_fix["ok"] is True
    assert res_fix["status"] == "needs_2d_fix"
    assert not called
    assert "right" in res_fix["fix_guides"]
    assert Path(res_fix["fix_guides"]["right"]["clay"]).is_file()
    assert Path(res_fix["fix_guides"]["right"]["normal"]).is_file()


def test_estimate_cameras_forwards_mapanything_manifest_and_depths(tmp_path):
    sculp, _, _ = eval3d.build_synthetic_sculpture_mesh()
    center = tuple(sculp.bounds.mean(axis=0).tolist())
    rig = cameras.make_turnaround_rig(
        (0, 90, 180, 270), elevation_deg=6.0, distance=240.0,
        width=128, height=128, hfov_deg=40.0, target=center,
    )
    img_paths = [_render_rgba_png(sculp, c, tmp_path / "in" / f"{c.id}.png") for c in rig]

    def fake_worker(root, worker_args):
        assert worker_args[0] == "estimate-cameras"
        out_dir = Path(worker_args[worker_args.index("--out-dir") + 1])
        depths_dir = out_dir / "depths"
        depths_dir.mkdir(parents=True, exist_ok=True)
        views_json = []
        for cam, ip in zip(rig, img_paths):
            rend = eval3d.render_pinhole(sculp, cam)
            d = np.where(rend.mask, rend.depth, 0.0).astype(np.float32)
            dp = depths_dir / f"{cam.id}_depth.npy"
            np.save(dp, d)
            entry = cam.to_dict()
            entry["image_path"] = str(ip)
            entry["depth_path"] = str(dp)
            views_json.append(entry)
        mpath = out_dir / "cameras_estimated.json"
        mpath.write_text(json.dumps({
            "schema_version": 1,
            "case_id": "est",
            "visibility_scope": "private",
            "camera_convention": "blender_nerf",
            "world_up_transform": np.eye(4).tolist(),
            "subject_center": list(center),
            "subject_extents": sculp.extents.tolist(),
            "views": views_json,
        }), encoding="utf-8")
        return {"ok": True, "command": "estimate-cameras", "manifest": str(mpath)}

    res = pixal3d_mv.prepare_and_reconstruct(
        images=img_paths,
        out_dir=tmp_path / "job_est",
        root=tmp_path,
        estimate_cameras=True,
        consistency_policy="report_only",
        skip_reconstruct=True,
        worker_runner=fake_worker,
    )
    assert res["ok"] is True
    assert res["estimator"] is not None
    assert res["estimator_warnings"] == []
    assert res["consistency"]["consistent"] is True

    # Hybrid turntable mode: --estimate-cameras + --azimuths keeps turntable extrinsics and MapAnything FoV.
    res_hyb = pixal3d_mv.prepare_and_reconstruct(
        images=img_paths,
        out_dir=tmp_path / "job_hyb",
        root=tmp_path,
        estimate_cameras=True,
        azimuths_deg=[0.0, 90.0, 180.0, 270.0],
        elevation_deg=6.0,
        distance=240.0,
        consistency_policy="report_only",
        skip_reconstruct=True,
        worker_runner=fake_worker,
    )
    assert res_hyb["ok"] is True
    t_hyb = json.loads(Path(res_hyb["transforms"]).read_text(encoding="utf-8"))
    assert all(fr["pose_source"] == "turnaround_fixed" and fr["focal_source"] == "mapanything" for fr in t_hyb["frames"])


def test_turnaround_ortho_and_p2_direct3d_refine_wiring(tmp_path):
    sculp, _, _ = eval3d.build_synthetic_sculpture_mesh()
    center = tuple(sculp.bounds.mean(axis=0).tolist())
    rig = cameras.make_turnaround_rig(
        (0, 90, 180, 270), elevation_deg=0.0, distance=1100.0,
        width=128, height=128, hfov_deg=8.0, target=center,
    )
    img_paths = [_render_rgba_png(sculp, c, tmp_path / "in" / f"{c.id}.png") for c in rig]

    worker_calls: list[list[str]] = []
    d3d_calls: list[dict] = []

    def fake_worker(root, worker_args):
        worker_calls.append(list(worker_args))
        out_p = Path(worker_args[worker_args.index("--output") + 1])
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_bytes(b"glTF")
        return {"ok": True, "command": worker_args[0], "output": str(out_p)}

    def fake_d3d(**kwargs):
        d3d_calls.append(dict(kwargs))
        out_p = Path(kwargs["output"])
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_bytes(b"glTF")
        return {"ok": True, "engine": "direct3d", "output": str(out_p)}

    res = pixal3d_mv.prepare_and_reconstruct(
        images=img_paths,
        out_dir=tmp_path / "job_p2",
        root=tmp_path,
        turnaround_ortho=True,
        consistency_policy="report_only",
        resolution=1536,
        refine="direct3d",
        d3d_steps=15,
        d3d_cfg=4.0,
        d3d_max_tokens=56000,
        worker_runner=fake_worker,
        d3d_runner=fake_d3d,
    )
    assert res["ok"] is True
    assert all(rec["hfov_deg_square"] == pytest.approx(8.0, abs=0.05) for rec in res["padding"])
    assert len(worker_calls) == 2
    # Stage 1 (Pixal3D MV) writes canonical Y-up mv_base.glb WITHOUT world-up so Direct3D coarse-mesh aligns 1:1.
    assert worker_calls[0][0] == "reconstruct"
    assert "--apply-world-up" not in worker_calls[0]
    assert worker_calls[0][worker_calls[0].index("--output") + 1].endswith("mv_base.glb")
    # Stage 2 (Direct3D-V3) refines mv_base.glb using front square view at 1536 with official defaults.
    assert len(d3d_calls) == 1
    assert d3d_calls[0]["resolution"] == 1536
    assert d3d_calls[0]["d3d_steps"] == 15 and d3d_calls[0]["d3d_cfg"] == 4.0 and d3d_calls[0]["d3d_max_tokens"] == 56000
    assert Path(d3d_calls[0]["coarse_mesh"]).name == "mv_base.glb"
    # Stage 3 (fuse-p2) fuses front Direct3D with MV base rear and applies world-up + exports raw.glb.
    assert worker_calls[1][0] == "fuse-p2"
    assert "--apply-world-up" in worker_calls[1]
    assert "--no-rear-blend" not in worker_calls[1]
    assert "p2_refinement" in res
