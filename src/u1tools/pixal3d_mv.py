"""P1 multi-view orchestrator (core .venv, no torch imports): Pixal3D MV + MapAnything + MV consistency."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps
from scipy.signal import fftconvolve

from u1tools import trellis
from u1tools.cameras import (
    ai3d_mv_cache_root,
    ai3d_mv_venv_dir,
    export_pixal3d_transforms,
    load_eval3d_manifest,
    make_turnaround_rig,
    normalize_rig_to_canonical_front,
    pad_to_square_camera,
    save_eval3d_manifest,
)
from u1tools.eval3d import PinholeCamera
from u1tools.iojson import emit
from u1tools.mv_consistency import ConsistencyView, check_multiview_consistency
from u1tools.packs import python_in
from u1tools.paths import repo_root

WORKER_PATH = Path(__file__).with_name("pixal3d_mv_worker.py").resolve()
DEFAULT_VIEW_NAMES = ("front", "right", "back", "left")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _has_meaningful_alpha(img: Image.Image) -> bool:
    if img.mode != "RGBA":
        return False
    a = np.asarray(img.getchannel("A"), dtype=np.uint8)
    return bool(np.any(a < 250) and np.any(a > 0))


def _locate_cutout_offset(orig_rgb: np.ndarray, cut_rgba: np.ndarray) -> tuple[int, int, float]:
    """Recover exact 1:1 integer translation (x0, y0) of trellis-cli alpha_to_cutout inside orig_rgb.

    Because alpha_to_cutout copies foreground pixels at exact 1:1 scale without resampling,
    masked L2 template matching via FFT recovers (x0, y0) to 0.0 px error.
    """
    alpha = cut_rgba[:, :, 3]
    opaque = alpha >= 250
    if int(np.sum(opaque)) < 16:
        opaque = alpha >= 128
    ys, xs = np.where(opaque)
    if len(ys) == 0:
        raise ValueError("BiRefNet cutout has no foreground pixels.")
    cy0, cy1 = int(ys.min()), int(ys.max()) + 1
    cx0, cx1 = int(xs.min()), int(xs.max()) + 1

    orig_gray = (0.299 * orig_rgb[:, :, 0] + 0.587 * orig_rgb[:, :, 1] + 0.114 * orig_rgb[:, :, 2]).astype(np.float64) / 255.0
    cut_gray = (0.299 * cut_rgba[cy0:cy1, cx0:cx1, 0]
                + 0.587 * cut_rgba[cy0:cy1, cx0:cx1, 1]
                + 0.114 * cut_rgba[cy0:cy1, cx0:cx1, 2]).astype(np.float64) / 255.0
    mask = opaque[cy0:cy1, cx0:cx1].astype(np.float64)
    m_sum = float(mask.sum())

    th, tw = cut_gray.shape
    oh, ow = orig_gray.shape
    if th > oh or tw > ow:
        raise ValueError(f"Cutout foreground ({tw}x{th}) exceeds original image ({ow}x{oh}).")

    # Masked SSD: sum(M * (I - T)^2) = conv(I^2, M_flip) - 2*conv(I, (M*T)_flip) + sum(M * T^2)
    m_flip = mask[::-1, ::-1]
    mt_flip = (mask * cut_gray)[::-1, ::-1]
    term_i2 = fftconvolve(orig_gray * orig_gray, m_flip, mode="valid")
    term_it = fftconvolve(orig_gray, mt_flip, mode="valid")
    term_t2 = float(np.sum(mask * cut_gray * cut_gray))
    ssd = np.maximum(term_i2 - 2.0 * term_it + term_t2, 0.0)
    flat_idx = int(np.argmin(ssd))
    oy, ox = divmod(flat_idx, ssd.shape[1])

    patch = orig_gray[oy : oy + th, ox : ox + tw]
    mae = float(np.sum(np.abs(patch - cut_gray) * mask) / max(m_sum, 1.0))
    return int(ox - cx0), int(oy - cy0), mae


def matte_preserve_framing(src: Path, dest_rgba: Path, root: Path) -> dict[str, Any]:
    """Produce an RGBA PNG with identical (W, H) framing using existing alpha or local BiRefNet (--bg-only)."""
    with Image.open(src) as opened:
        img = ImageOps.exif_transpose(opened)
        if _has_meaningful_alpha(img):
            rgba = img.convert("RGBA")
            dest_rgba.parent.mkdir(parents=True, exist_ok=True)
            rgba.save(dest_rgba)
            return {"source": str(src), "output": str(dest_rgba), "method": "existing_alpha", "size": list(rgba.size)}
        rgb_img = img.convert("RGB")
        orig_rgb = np.asarray(rgb_img, dtype=np.uint8)

    env_ai3d = root / ".venv-ai3d"
    exe = trellis.binary(env_ai3d)
    if not exe or not exe.is_file():
        raise ValueError(
            f"Input '{src.name}' has no alpha channel and local trellis-cli (BiRefNet) is not installed. "
            "Supply pre-matted RGBA PNGs or install ai3d-local."
        )

    with tempfile.TemporaryDirectory(prefix="u1_birefnet_") as tmp:
        tmp_dir = Path(tmp)
        in_png = tmp_dir / "in.png"
        rgb_img.save(in_png)
        cmd = [
            str(exe), str(in_png), str(tmp_dir / "matte.glb"),
            "--models", str(trellis.weights_dir(env_ai3d)),
            "--birefnet", "--bg-only",
        ]
        child_env = trellis.runtime_env({
            k: v for k, v in os.environ.items()
            if k.upper() not in {"PRINTER_API_KEY", "SNAPMAKER_U1_API_KEY", "FAL_KEY", "PYTHONPATH"}
        })
        proc = subprocess.run(cmd, cwd=tmp_dir, stdout=sys.stderr, stderr=sys.stderr, env=child_env, timeout=300)
        cut_path = tmp_dir / "matte_cutout.png"
        if proc.returncode != 0 or not cut_path.is_file():
            raise RuntimeError(f"Local BiRefNet matting failed on '{src.name}' (rc={proc.returncode}).")
        cut_rgba = np.asarray(Image.open(cut_path).convert("RGBA"), dtype=np.uint8)

    x0, y0, mae = _locate_cutout_offset(orig_rgb, cut_rgba)
    if mae > 0.08:
        raise RuntimeError(
            f"Could not align BiRefNet cutout back to '{src.name}' framing (MAE={mae:.4f})."
        )
    oh, ow = orig_rgb.shape[:2]
    sz = cut_rgba.shape[0]
    full_alpha = np.zeros((oh, ow), dtype=np.uint8)
    dst_y0, dst_y1 = max(0, y0), min(oh, y0 + sz)
    dst_x0, dst_x1 = max(0, x0), min(ow, x0 + sz)
    src_y0, src_y1 = dst_y0 - y0, dst_y1 - y0
    src_x0, src_x1 = dst_x0 - x0, dst_x1 - x0
    full_alpha[dst_y0:dst_y1, dst_x0:dst_x1] = cut_rgba[src_y0:src_y1, src_x0:src_x1, 3]

    out_arr = np.dstack([orig_rgb, full_alpha])
    dest_rgba.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out_arr, mode="RGBA").save(dest_rgba)
    return {
        "source": str(src),
        "output": str(dest_rgba),
        "method": "local_birefnet_exact_framing",
        "size": [ow, oh],
        "offset_xy": [x0, y0],
        "align_mae": round(mae, 5),
    }


def _worker_python(root: Path) -> Path:
    venv_dir = ai3d_mv_venv_dir(root)
    py = python_in(venv_dir)
    if not py.is_file():
        raise ValueError(
            f"Isolated P1 PyTorch venv not found at {venv_dir}. Set U1_AI3D_CACHE_DIR or install P1 runtime."
        )
    return py


def run_worker(root: Path, worker_args: list[str], *, timeout: int = 3600) -> dict[str, Any]:
    py = _worker_python(root)
    cache_root = ai3d_mv_cache_root(root)
    cmd = [str(py), str(WORKER_PATH), "--cache-dir", str(cache_root), *worker_args]
    child_env = {
        k: v for k, v in os.environ.items()
        if k.upper() not in {"PRINTER_API_KEY", "SNAPMAKER_U1_API_KEY", "FAL_KEY", "PYTHONPATH"}
    }
    child_env["U1_AI3D_CACHE_DIR"] = str(cache_root)
    proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace", env=child_env, timeout=timeout)
    if proc.stderr:
        sys.stderr.write(proc.stderr)
        sys.stderr.flush()
    out_text = (proc.stdout or "").strip()
    if not out_text:
        raise RuntimeError(f"pixal3d_mv_worker produced no stdout JSON (rc={proc.returncode}).")
    try:
        payload = json.loads(out_text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"pixal3d_mv_worker returned invalid JSON (rc={proc.returncode}): {out_text[:400]}") from exc
    if proc.returncode != 0 or not payload.get("ok"):
        raise RuntimeError(payload.get("error") or f"pixal3d_mv_worker failed (rc={proc.returncode})")
    return payload


def _estimate_subject_box_from_views(
    views: list[ConsistencyView],
    hint_center: list[float] | None = None,
    hint_extents: list[float] | None = None,
) -> tuple[np.ndarray, float]:
    """Compute robust 3D subject center and max extent in the rig world frame."""
    from u1tools.mv_consistency import _build_voxel_grid, _estimate_subject_bbox, _project_voxels_in_mask

    if len(views) >= 2:
        try:
            lo, hi = _estimate_subject_bbox(views)
            pts, _ = _build_voxel_grid(lo, hi, 48)
            votes = np.zeros(len(pts), dtype=np.int64)
            for vw in views:
                ins, _, _, _ = _project_voxels_in_mask(pts, vw)
                votes += ins.astype(np.int64)
            occ = votes == len(views)
            if int(occ.sum()) < 16:
                occ = votes >= max(1, len(views) - 1)
            if int(occ.sum()) >= 8:
                sel = pts[occ]
                v_lo = sel.min(axis=0)
                v_hi = sel.max(axis=0)
                center = 0.5 * (v_lo + v_hi)
                extent = float(np.max(v_hi - v_lo))
                if extent > 1e-5:
                    return center, extent
        except Exception:
            pass
    if hint_center is not None and hint_extents is not None:
        ext = float(max(hint_extents))
        if ext > 1e-5:
            return np.asarray(hint_center, dtype=np.float64), ext
    return np.zeros(3, dtype=np.float64), 1.0


def _scale_canonical_rig(
    cameras: list[PinholeCamera],
    world_to_canon_rigid: np.ndarray,
    subject_extent: float,
    *,
    target_fill: float = 0.88,
) -> tuple[list[PinholeCamera], np.ndarray, float]:
    """Isotropically scale canonical camera translations so subject fits [-0.44, +0.44]^3 with mesh_scale=1.0."""
    scale = float(target_fill / max(subject_extent, 1e-6))
    scaled_cams: list[PinholeCamera] = []
    for cam in cameras:
        d = cam.to_dict()
        c2w = np.asarray(d["camera_to_world"], dtype=np.float64)
        c2w[:3, 3] *= scale
        d["camera_to_world"] = c2w.tolist()
        scaled_cams.append(PinholeCamera.from_dict(d))

    # world_to_pixal = diag(s, s, s, 1) @ world_to_canon_rigid
    # pixal_to_world = inv(world_to_canon_rigid) @ diag(1/s, 1/s, 1/s, 1)
    inv_s = np.diag([1.0 / scale, 1.0 / scale, 1.0 / scale, 1.0])
    pixal_to_world = np.linalg.inv(world_to_canon_rigid) @ inv_s
    return scaled_cams, pixal_to_world, scale


def _pad_depth_to_square(depth: np.ndarray | None, pad_ltrb: tuple[int, int, int, int]) -> np.ndarray | None:
    if depth is None:
        return None
    pl, pt, pr, pb = pad_ltrb
    if pl == 0 and pt == 0 and pr == 0 and pb == 0:
        return depth
    return np.pad(depth, ((pt, pb), (pl, pr)), mode="constant", constant_values=0.0)


def prepare_and_reconstruct(
    *,
    images: list[Path],
    out_dir: Path,
    root: Path,
    cameras_manifest: Path | None = None,
    estimate_cameras: bool = False,
    azimuths_deg: list[float] | None = None,
    elevation_deg: float = 0.0,
    hfov_deg: float = 40.0,
    distance: float = 2.5,
    turnaround_ortho: bool = False,
    consistency_policy: str = "report_only",
    resolution: int = 1024,
    seed: int = 42,
    max_num_tokens: int = 49152,
    remesh_band: float = 1.0,
    decimation_target: int = 1_000_000,
    low_vram: bool = True,
    apply_world_up: bool = True,
    write_world_stl: bool = True,
    target_fill: float = 0.88,
    skip_reconstruct: bool = False,
    refine: str = "none",
    refine_resolution: int | None = None,
    d3d_steps: int = 15,
    d3d_cfg: float = 4.0,
    d3d_max_tokens: int = trellis.D3D_MAX_TOKENS_SAFE,
    fuse_rear: bool = True,
    worker_runner=None,
    d3d_runner=None,
) -> dict[str, Any]:
    """Full P1 (+ optional P2 Direct3D-V3) pipeline: validate -> matte -> cameras -> consistency -> MV -> refine."""
    if refine not in {"none", "direct3d"}:
        raise ValueError(f"Unsupported --refine backend: {refine} (use none or direct3d)")
    if turnaround_ortho:
        hfov_deg = 8.0
        distance = 7.5
    runner = worker_runner or run_worker
    if not images:
        raise ValueError("At least one view image is required.")
    resolved_imgs: list[Path] = []
    seen_hashes: set[str] = set()
    input_meta: list[dict[str, Any]] = []
    for p in images:
        rp = Path(p).resolve()
        if not rp.is_file():
            raise FileNotFoundError(f"Requested input view is missing: {rp}")
        digest = _sha256(rp)
        if digest in seen_hashes:
            raise ValueError(f"Duplicate input image detected: {rp.name}")
        seen_hashes.add(digest)
        resolved_imgs.append(rp)
        input_meta.append({"path": str(rp), "sha256": digest})

    out_dir = out_dir.resolve()
    work_dir = out_dir / "mv_work"
    matte_dir = work_dir / "matted"
    sq_dir = work_dir / "square"
    cons_dir = out_dir / "consistency"
    for d in (work_dir, matte_dir, sq_dir):
        d.mkdir(parents=True, exist_ok=True)

    # 1. Resolve camera source & view IDs
    raw_cameras: list[PinholeCamera]
    depth_paths: list[Path | None] = [None] * len(resolved_imgs)
    estimator_report: dict[str, Any] | None = None
    hint_center: list[float] | None = None
    hint_extents: list[float] | None = None

    if cameras_manifest is not None:
        loaded_cams, manifest_data = load_eval3d_manifest(cameras_manifest.resolve())
        # Filter to 'used' views if manifest also carries holdout views for P0 evaluation.
        used_cams = [c for c in loaded_cams if c.split == "used"]
        if len(used_cams) == len(resolved_imgs):
            raw_cameras = used_cams
        elif len(loaded_cams) == len(resolved_imgs):
            raw_cameras = loaded_cams
        else:
            raise ValueError(
                f"Manifest '{cameras_manifest.name}' has {len(used_cams)} used ({len(loaded_cams)} total) views, "
                f"but {len(resolved_imgs)} image(s) were supplied."
            )
        hint_center = manifest_data.get("subject_center")
        hint_extents = manifest_data.get("subject_extents")
        view_ids = [c.id for c in raw_cameras]
    else:
        if len(resolved_imgs) <= len(DEFAULT_VIEW_NAMES):
            view_ids = list(DEFAULT_VIEW_NAMES[: len(resolved_imgs)])
        else:
            view_ids = [f"view_{i:02d}" for i in range(len(resolved_imgs))]
        raw_cameras = []

    # 2. Obtain RGBA with exact original (W, H) framing (existing alpha or local BiRefNet).
    matted_paths: list[Path] = []
    matting_log: list[dict[str, Any]] = []
    for vid, src in zip(view_ids, resolved_imgs):
        dst = matte_dir / f"{vid}.png"
        info = matte_preserve_framing(src, dst, root)
        matted_paths.append(dst)
        matting_log.append(info)

    # 3. Estimate cameras via MapAnything or synthesize turnaround rig if no manifest was given.
    estimator_warnings: list[str] = []
    if not raw_cameras:
        if estimate_cameras:
            est_dir = work_dir / "mapanything"
            est_args = [
                "estimate-cameras",
                "--images", *[str(p) for p in resolved_imgs],
                "--view-ids", *view_ids,
                "--alpha-masks", *[str(p) for p in matted_paths],
                "--out-dir", str(est_dir),
            ]
            estimator_report = runner(root, est_args)
            est_manifest = Path(estimator_report["manifest"])
            est_cameras, est_data = load_eval3d_manifest(est_manifest)
            hint_center = est_data.get("subject_center")
            hint_extents = est_data.get("subject_extents")
            for idx, v_entry in enumerate(est_data.get("views", [])):
                dp = v_entry.get("depth_path")
                depth_paths[idx] = Path(dp) if dp and Path(dp).is_file() else None

            if azimuths_deg is not None:
                # Hybrid turntable mode: keep calibrated turntable extrinsics while using
                # MapAnything's per-view horizontal FoV and metric depth maps.
                est_hfov = float(np.median([math.degrees(c.hfov_rad) for c in est_cameras]))
                with Image.open(matted_paths[0]) as im0:
                    w0, h0 = im0.size
                raw_cameras = make_turnaround_rig(
                    azimuths_deg,
                    view_ids=view_ids,
                    elevation_deg=elevation_deg,
                    distance=distance,
                    width=w0,
                    height=h0,
                    hfov_deg=est_hfov,
                    pose_source="turnaround_fixed",
                    focal_source="mapanything",
                )
                hint_center = None
                hint_extents = None
            else:
                raw_cameras = est_cameras
                if len(raw_cameras) >= 3:
                    c0_r = raw_cameras[0].camera_to_world[:3, :3]
                    max_ang = 0.0
                    for cam in raw_cameras[1:]:
                        r_rel = c0_r.T @ cam.camera_to_world[:3, :3]
                        tr = float(np.clip((np.trace(r_rel) - 1.0) * 0.5, -1.0, 1.0))
                        max_ang = max(max_ang, math.degrees(math.acos(tr)))
                    if max_ang < 45.0:
                        estimator_warnings.append(
                            f"ESTIMATED_POSES_COLLAPSED: max relative camera rotation from view 0 is only {max_ang:.1f} deg. "
                            "On turntable captures with a static background or sparse 90 deg views, supply --azimuths "
                            "(hybrid mode keeps MapAnything FoV + depth) or --cameras."
                        )
        else:
            az = azimuths_deg
            if az is None:
                if len(resolved_imgs) == 1:
                    az = [0.0]
                elif len(resolved_imgs) == 3:
                    az = [0.0, 90.0, 180.0]
                elif len(resolved_imgs) == 4:
                    az = [0.0, 90.0, 180.0, 270.0]
                else:
                    az = [i * (360.0 / len(resolved_imgs)) for i in range(len(resolved_imgs))]
            with Image.open(matted_paths[0]) as im0:
                w0, h0 = im0.size
            raw_cameras = make_turnaround_rig(
                az,
                view_ids=view_ids,
                elevation_deg=elevation_deg,
                distance=distance,
                width=w0,
                height=h0,
                hfov_deg=hfov_deg,
            )

    # 4. Pad every view symmetrically to square without aspect-ratio stretch and update intrinsics.
    sq_imgs: list[Image.Image] = []
    sq_paths: list[Path] = []
    sq_cams: list[PinholeCamera] = []
    sq_depths: list[np.ndarray | None] = []
    pad_records: list[dict[str, Any]] = []

    for idx, (vid, mp, cam) in enumerate(zip(view_ids, matted_paths, raw_cameras)):
        with Image.open(mp) as im:
            sq_im, sq_cam, pad_ltrb = pad_to_square_camera(im, cam, rectify=True)
        out_sq = sq_dir / f"{vid}.png"
        sq_im.save(out_sq)
        sq_imgs.append(sq_im)
        sq_paths.append(out_sq)
        sq_cams.append(sq_cam)
        depth_arr = np.load(depth_paths[idx]) if depth_paths[idx] is not None else None
        sq_depths.append(_pad_depth_to_square(depth_arr, pad_ltrb))
        pad_records.append({
            "view_id": vid,
            "orig_size": [cam.width, cam.height],
            "square_size": [sq_cam.width, sq_cam.height],
            "pad_ltrb": list(pad_ltrb),
            "hfov_deg_square": round(math.degrees(sq_cam.hfov_rad), 3),
        })

    # 5. Multi-View Consistency Check (when V >= 2)
    consistency_report: dict[str, Any] | None = None
    active_indices = list(range(len(sq_cams)))
    excluded_views: list[str] = []
    conf_rel_paths: list[str | None] = [None] * len(sq_cams)

    if len(sq_cams) >= 2:
        cviews = [
            ConsistencyView(
                camera=cam,
                image_rgba=np.asarray(im, dtype=np.uint8),
                depth_map=dep,
            )
            for cam, im, dep in zip(sq_cams, sq_imgs, sq_depths)
        ]
        consistency_report = check_multiview_consistency(
            cviews,
            policy=consistency_policy,
            out_dir=cons_dir,
        )
        per_view_by_id = {v["view_id"]: v for v in consistency_report.get("views", [])}
        if consistency_policy == "mask_or_exclude":
            kept_idx: list[int] = []
            for idx, cam in enumerate(sq_cams):
                vinfo = per_view_by_id.get(cam.id, {})
                if vinfo.get("applied_action") == "exclude_view":
                    excluded_views.append(cam.id)
                    continue
                kept_idx.append(idx)
                cpath = vinfo.get("confidence_mask_png")
                if vinfo.get("applied_action") == "mask_region" and cpath and Path(cpath).is_file():
                    dst_c = sq_dir / f"{cam.id}_confidence.png"
                    Image.open(cpath).convert("L").save(dst_c)
                    conf_rel_paths[idx] = dst_c.name
            if not kept_idx:
                raise ValueError(
                    "All views were excluded by mask_or_exclude consistency policy; review consistency/consistency_report.json."
                )
            active_indices = kept_idx
        elif consistency_policy == "propose_2d_fix" and not consistency_report.get("consistent", True):
            return {
                "ok": True,
                "status": "needs_2d_fix",
                "out_dir": str(out_dir),
                "consistency": consistency_report,
                "fix_guides": consistency_report.get("fix_guides", {}),
                "padding": pad_records,
                "estimator": estimator_report,
                "next": "Inspect consistency/consistency_report.json and fix_guides, repair the flagged 2D view(s), then re-run.",
            }

    # 6. Normalize active rig to canonical front view (index 0) and scale to fit [-0.44, +0.44]^3.
    active_cams = [sq_cams[i] for i in active_indices]
    active_cviews = [
        ConsistencyView(camera=sq_cams[i], image_rgba=np.asarray(sq_imgs[i], dtype=np.uint8), depth_map=sq_depths[i])
        for i in active_indices
    ]
    subj_center, subj_extent = _estimate_subject_box_from_views(active_cviews, hint_center, hint_extents)
    rigid_cams, w2c_rigid, _ = normalize_rig_to_canonical_front(
        active_cams, main_index=0, subject_center=subj_center
    )
    canon_cams, pixal_to_world, rig_scale = _scale_canonical_rig(
        rigid_cams, w2c_rigid, subj_extent, target_fill=target_fill
    )

    active_rel_imgs = [sq_paths[i].name for i in active_indices]
    active_rel_confs = [conf_rel_paths[i] for i in active_indices]
    transforms_path = sq_dir / "transforms.json"
    export_pixal3d_transforms(
        canon_cams,
        active_rel_imgs,
        transforms_path,
        mesh_scale=1.0,
        world_up_transform=pixal_to_world,
        confidence_mask_rel_paths=active_rel_confs if any(active_rel_confs) else None,
    )
    save_eval3d_manifest(
        work_dir / "cameras_square_world.json",
        sq_cams,
        case_id=out_dir.name,
        world_up_transform=pixal_to_world,
    )

    prep_summary: dict[str, Any] = {
        "ok": True,
        "out_dir": str(out_dir),
        "transforms": str(transforms_path),
        "inputs": input_meta,
        "matting": matting_log,
        "padding": pad_records,
        "views_used": [sq_cams[i].id for i in active_indices],
        "views_excluded": excluded_views,
        "subject_center": subj_center.tolist(),
        "subject_extent": round(float(subj_extent), 5),
        "rig_scale_to_canonical": round(float(rig_scale), 6),
        "world_up_transform": pixal_to_world.tolist(),
        "consistency": consistency_report,
        "estimator": estimator_report,
        "estimator_warnings": estimator_warnings,
    }
    if skip_reconstruct:
        prep_summary["status"] = "prepared_only"
        return prep_summary

    # 7. Run Pixal3D MV shape-only reconstruction inside isolated GPU venv.
    raw_glb = out_dir / "ai3d" / "raw.glb"
    mv_base_glb = (out_dir / "ai3d" / "mv_base.glb") if refine == "direct3d" else raw_glb
    world_stl = out_dir / "mesh_world.stl" if write_world_stl else None
    rec_args = [
        "reconstruct",
        "--transforms", str(transforms_path),
        "--output", str(mv_base_glb),
        "--resolution", str(resolution),
        "--seed", str(seed),
        "--max-num-tokens", str(max_num_tokens),
        "--remesh-band", str(remesh_band),
        "--decimation-target", str(decimation_target),
    ]
    if not low_vram:
        rec_args.append("--no-low-vram")
    if apply_world_up and refine == "none":
        rec_args.append("--apply-world-up")
    if world_stl is not None and refine == "none":
        rec_args += ["--output-world-stl", str(world_stl)]

    worker_report = runner(root, rec_args)
    prep_summary["worker"] = worker_report

    # 8. Optional P2 Direct3D-V3 coarse-mesh refinement + visibility-safe directional rear fusion.
    if refine == "direct3d":
        ref_res = int(refine_resolution or resolution)
        d3d_glb = out_dir / "ai3d" / f"d3d_refined_{ref_res}.glb"
        front_sq = sq_paths[active_indices[0]]
        if d3d_runner is not None:
            d3d_report = d3d_runner(
                root=root,
                image=front_sq,
                coarse_mesh=mv_base_glb,
                output=d3d_glb,
                resolution=ref_res,
                seed=seed,
                d3d_steps=d3d_steps,
                d3d_cfg=d3d_cfg,
                d3d_max_tokens=d3d_max_tokens,
            )
        else:
            env_dir = root / ".venv-ai3d"
            cli_path = trellis.find_cli(env_dir)
            if not cli_path:
                raise FileNotFoundError("trellis-cli not found in .venv-ai3d for P2 Direct3D-V3 refinement.")
            missing_d3d = trellis.missing_model_weights(env_dir, "direct3d")
            if missing_d3d:
                raise FileNotFoundError(f"Missing Direct3D-V3 weights in .venv-ai3d: {', '.join(missing_d3d)}")
            d3d_args = trellis.cli_args(
                cli_path,
                [front_sq],
                d3d_glb,
                trellis.weights_dir(env_dir),
                resolution=ref_res,
                seed=seed,
                model="direct3d",
                coarse_mesh=str(mv_base_glb),
                d3d_steps=int(d3d_steps),
                d3d_cfg=float(d3d_cfg),
                d3d_max_tokens=int(d3d_max_tokens),
            )
            proc = subprocess.run(d3d_args, capture_output=True, text=True, env=trellis.runtime_env(), check=False)
            if proc.returncode != 0 or not d3d_glb.is_file():
                raise RuntimeError(f"Direct3D-V3 P2 refinement failed (rc={proc.returncode}): {proc.stderr[-800:]}")
            d3d_report = {
                "ok": True,
                "engine": "direct3d",
                "output": str(d3d_glb),
                "coarse_mesh": str(mv_base_glb),
                "guide_image": str(front_sq),
                "resolution": ref_res,
                "d3d_steps": int(d3d_steps),
                "d3d_cfg": float(d3d_cfg),
                "d3d_max_tokens": int(d3d_max_tokens),
            }

        fuse_args = [
            "fuse-p2",
            "--refined-glb", str(d3d_glb),
            "--base-glb", str(mv_base_glb),
            "--output", str(raw_glb),
            "--transforms", str(transforms_path),
            "--decimation-target", str(decimation_target),
        ]
        if not fuse_rear or len(active_indices) < 2:
            fuse_args.append("--no-rear-blend")
        if apply_world_up:
            fuse_args.append("--apply-world-up")
        if world_stl is not None:
            fuse_args += ["--output-world-stl", str(world_stl)]
        fuse_report = runner(root, fuse_args)
        prep_summary["p2_refinement"] = {
            "mv_base_glb": str(mv_base_glb),
            "direct3d": d3d_report,
            "fusion": fuse_report,
        }

    prep_summary["raw_glb"] = str(raw_glb)
    if world_stl is not None:
        prep_summary["world_stl"] = str(world_stl)
    (out_dir / "mv_reconstruct_report.json").write_text(json.dumps(prep_summary, indent=2), encoding="utf-8")
    return prep_summary


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="u1 mv-reconstruct", allow_abbrev=False)
    p.add_argument("images", nargs="+", type=Path, help="Input views (front [right back left ...])")
    p.add_argument("-d", "--dir", required=True, type=Path, help="Output job directory")
    p.add_argument("--cameras", type=Path, help="Known P0/P1 camera manifest JSON")
    p.add_argument("--estimate-cameras", action="store_true", help="Estimate cameras & depth via MapAnything (Apache 2.0)")
    p.add_argument("--azimuths", help="Comma-separated turnaround azimuths in degrees (e.g. 0,90,180,270)")
    p.add_argument("--elevation", type=float, default=0.0, help="Turnaround elevation in degrees")
    p.add_argument("--fov", type=float, default=40.0, help="Turnaround horizontal FoV in degrees")
    p.add_argument("--distance", type=float, default=2.5, help="Turnaround camera distance")
    p.add_argument("--turnaround-ortho", action="store_true", help="Near-orthographic turnaround preset (hfov=8 deg, distance=7.5)")
    p.add_argument(
        "--consistency-policy",
        choices=("report_only", "mask_or_exclude", "propose_2d_fix"),
        default="report_only",
    )
    p.add_argument("--resolution", type=int, choices=(1024, 1536), default=1024)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--max-num-tokens", type=int, default=49152)
    p.add_argument("--remesh-band", type=float, default=1.0)
    p.add_argument("--decimation-target", type=int, default=1_000_000)
    p.add_argument("--no-low-vram", action="store_true")
    p.add_argument("--no-world-up", action="store_true", help="Keep raw GLB in canonical Pixal3D frame")
    p.add_argument("--skip-reconstruct", action="store_true", help="Prepare cameras, square views & consistency only")
    p.add_argument("--refine", choices=("none", "direct3d"), default="none", help="Optional P2 local detail refinement stage")
    p.add_argument("--refine-res", type=int, choices=(1024, 1536), default=None, help="Direct3D-V3 refinement resolution (default: --resolution)")
    p.add_argument("--d3d-steps", type=int, default=15, help="Direct3D-V3 steps (upstream default: 15)")
    p.add_argument("--d3d-cfg", type=float, default=4.0, help="Direct3D-V3 CFG scale (upstream default: 4.0)")
    p.add_argument("--d3d-max-tokens", type=int, default=trellis.D3D_MAX_TOKENS_SAFE, help="Direct3D-V3 max tokens (< 65535 CUDA limit)")
    p.add_argument("--no-fuse-rear", action="store_true", help="Skip visibility-safe rear-detail fusion from P1 MV base")
    args = p.parse_args(argv)

    try:
        az = [float(x.strip()) for x in args.azimuths.split(",") if x.strip()] if args.azimuths else None
        res = prepare_and_reconstruct(
            images=args.images,
            out_dir=args.dir,
            root=repo_root(),
            cameras_manifest=args.cameras,
            estimate_cameras=bool(args.estimate_cameras),
            azimuths_deg=az,
            elevation_deg=float(args.elevation),
            hfov_deg=float(args.fov),
            distance=float(args.distance),
            turnaround_ortho=bool(args.turnaround_ortho),
            consistency_policy=args.consistency_policy,
            resolution=int(args.resolution),
            seed=int(args.seed),
            max_num_tokens=int(args.max_num_tokens),
            remesh_band=float(args.remesh_band),
            decimation_target=int(args.decimation_target),
            low_vram=not args.no_low_vram,
            apply_world_up=not args.no_world_up,
            skip_reconstruct=bool(args.skip_reconstruct),
            refine=args.refine,
            refine_resolution=args.refine_res,
            d3d_steps=int(args.d3d_steps),
            d3d_cfg=float(args.d3d_cfg),
            d3d_max_tokens=int(args.d3d_max_tokens),
            fuse_rear=not args.no_fuse_rear,
        )
    except Exception as exc:
        res = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    return emit({"tool": "u1-mv-reconstruct", **res})


if __name__ == "__main__":
    raise SystemExit(main())
