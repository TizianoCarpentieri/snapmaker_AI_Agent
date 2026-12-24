"""P1 Multi-View Consistency Check (silhouette visual hull, epipolar internal edges,
opposite-view internal mirroring cross-checked with orthogonal views, depth/occlusion order).

Detects and localizes conflicting views or regions before 3D fusion and supports three explicit
mitigation policies: report_only, mask_or_exclude, and propose_2d_fix (reprojecting silhouette,
depth, normal, clay, RGB and inpaint mask from the coherent views into the conflicting camera).
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import (
    binary_dilation,
    binary_erosion,
    distance_transform_edt,
    gaussian_filter,
    sobel,
)
import trimesh

from u1tools.cameras import load_eval3d_manifest
from u1tools.eval3d import PinholeCamera, project_points, render_pinhole
from u1tools.iojson import emit
from u1tools.mesh import _voxel_boundary_mesh, load_mesh
from u1tools.paths import load_dotenv, repo_root


@dataclass
class ConsistencyView:
    camera: PinholeCamera
    image_rgba: np.ndarray             # (H, W, 4) uint8
    depth_map: np.ndarray | None = None  # optional (H, W) float32 metric depth (inf/<=0 = bg)

    @property
    def mask(self) -> np.ndarray:
        return self.image_rgba[:, :, 3] >= 128

    @property
    def rgb(self) -> np.ndarray:
        return self.image_rgba[:, :, :3]


def _cam_forward(cam: PinholeCamera) -> np.ndarray:
    # Blender/NeRF: camera looks along -Z in camera frame => world forward = -c2w[:3, 2].
    f = -np.asarray(cam.camera_to_world[:3, 2], dtype=np.float64)
    return f / max(float(np.linalg.norm(f)), 1e-12)


def _cam_pos(cam: PinholeCamera) -> np.ndarray:
    return np.asarray(cam.camera_to_world[:3, 3], dtype=np.float64)


def _estimate_subject_bbox(views: list[ConsistencyView]) -> tuple[np.ndarray, np.ndarray]:
    """Estimate a conservative 3D bounding box around the optical-axis intersection / object center."""
    # Find least-squares point closest to all optical rays.
    a_mat = np.zeros((3, 3), dtype=np.float64)
    b_vec = np.zeros(3, dtype=np.float64)
    for vw in views:
        o = _cam_pos(vw.camera)
        d = _cam_forward(vw.camera)
        proj = np.eye(3) - np.outer(d, d)
        a_mat += proj
        b_vec += proj @ o
    if abs(float(np.linalg.det(a_mat))) > 1e-9:
        center = np.linalg.solve(a_mat, b_vec)
    else:
        center = np.zeros(3, dtype=np.float64)

    # Estimate radius from each view's silhouette span projected at the distance to center.
    radii = []
    for vw in views:
        m = vw.mask
        if not np.any(m):
            continue
        ys, xs = np.where(m)
        dist = max(float(np.linalg.norm(_cam_pos(vw.camera) - center)), 1e-3)
        rx = 0.5 * (float(xs.max() - xs.min()) + 1.0) * dist / vw.camera.fx
        ry = 0.5 * (float(ys.max() - ys.min()) + 1.0) * dist / vw.camera.fy
        radii.append(max(rx, ry))
    rad = (max(radii) * 1.25) if radii else 1.0
    return center - rad, center + rad


def _build_voxel_grid(lo: np.ndarray, hi: np.ndarray, grid_n: int) -> tuple[np.ndarray, float]:
    span = hi - lo
    step = float(np.max(span)) / max(grid_n - 1, 1)
    xs = lo[0] + (np.arange(grid_n) + 0.5) * step
    ys = lo[1] + (np.arange(grid_n) + 0.5) * step
    zs = lo[2] + (np.arange(grid_n) + 0.5) * step
    gx, gy, gz = np.meshgrid(xs, ys, zs, indexing="ij")
    pts = np.column_stack([gx.ravel(), gy.ravel(), gz.ravel()])
    return pts, step


def _project_voxels_in_mask(pts: np.ndarray, vw: ConsistencyView) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    uv, depth, in_front = project_points(pts, vw.camera)
    h, w = vw.camera.height, vw.camera.width
    px = np.floor(uv[:, 0]).astype(np.int64)
    py = np.floor(uv[:, 1]).astype(np.int64)
    valid = in_front & (px >= 0) & (px < w) & (py >= 0) & (py < h)
    inside = np.zeros(len(pts), dtype=bool)
    vi = np.flatnonzero(valid)
    if len(vi):
        inside[vi] = vw.mask[py[vi], px[vi]]
    return inside, px, py, depth


def _project_occupied_to_mask(
    occ_flat: np.ndarray,
    px: np.ndarray,
    py: np.ndarray,
    depth: np.ndarray,
    h: int,
    w: int,
    near: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Rasterize occupied voxel centers into (binary_mask, depth_buffer) for one camera."""
    sel = occ_flat & (depth >= near) & (px >= 0) & (px < w) & (py >= 0) & (py < h)
    mask = np.zeros((h, w), dtype=bool)
    dbuf = np.full((h, w), np.inf, dtype=np.float32)
    idx = np.flatnonzero(sel)
    if len(idx):
        mask[py[idx], px[idx]] = True
        np.minimum.at(dbuf, (py[idx], px[idx]), depth[idx].astype(np.float32))
        # Close 1-px voxel projection gaps cleanly.
        mask = binary_dilation(mask, iterations=1)
    return mask, dbuf


def _internal_gradient(vw: ConsistencyView, erode_px: int = 4) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute interior luminance, Sobel gradient magnitude, and eroded interior mask.

    Pads transparent background pixels with nearest foreground luma before filtering so
    internal gradients are invariant to arbitrary RGB values stored under alpha=0.
    """
    rgb = vw.rgb.astype(np.float32) / 255.0
    luma = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    if np.any(vw.mask) and not np.all(vw.mask):
        _, nearest_idx = distance_transform_edt(~vw.mask, return_indices=True)
        luma_pad = luma[nearest_idx[0], nearest_idx[1]]
    else:
        luma_pad = luma
    smooth = gaussian_filter(luma_pad, sigma=0.8)
    gx = sobel(smooth, axis=1)
    gy = sobel(smooth, axis=0)
    grad = np.hypot(gx, gy)
    inner = binary_erosion(vw.mask, iterations=max(2, erode_px), border_value=0)
    return luma, grad, inner


def _zncc(a: np.ndarray, b: np.ndarray) -> float:
    a = np.asarray(a, dtype=np.float64).ravel()
    b = np.asarray(b, dtype=np.float64).ravel()
    if len(a) < 16:
        return 0.0
    a0 = a - a.mean()
    b0 = b - b.mean()
    denom = float(np.linalg.norm(a0) * np.linalg.norm(b0))
    if denom < 1e-9:
        return 0.0
    return float(np.dot(a0, b0) / denom)


def _pose_azimuth_diagnostic(
    vh_occ_pts: np.ndarray,
    center: np.ndarray,
    vw: ConsistencyView,
    base_extra_frac: float,
    base_iou: float,
    silhouette_tol_px: float,
) -> tuple[float, float, float]:
    """Check if rotating camera azimuth around Z markedly reduces uncovered silhouette error."""
    if len(vh_occ_pts) == 0:
        return 0.0, base_extra_frac, base_iou
    best_deg = 0.0
    best_extra = base_extra_frac
    best_iou = base_iou
    h, w = vw.camera.height, vw.camera.width
    mask_area = max(int(np.sum(vw.mask)), 1)
    c2w0 = vw.camera.camera_to_world
    t_to_c = np.eye(4, dtype=np.float64)
    t_to_c[:3, 3] = -center
    t_from_c = np.eye(4, dtype=np.float64)
    t_from_c[:3, 3] = center

    for deg in (-25, -20, -15, -10, -5, 5, 10, 15, 20, 25):
        rot = trimesh.transformations.rotation_matrix(math.radians(deg), [0.0, 0.0, 1.0])
        c2w_rot = t_from_c @ rot @ t_to_c @ c2w0
        cam_rot = PinholeCamera.from_dict({**vw.camera.to_dict(), "camera_to_world": c2w_rot.tolist()})
        uv, depth, in_front = project_points(vh_occ_pts, cam_rot)
        px = np.floor(uv[:, 0]).astype(np.int64)
        py = np.floor(uv[:, 1]).astype(np.int64)
        sel = in_front & (px >= 0) & (px < w) & (py >= 0) & (py < h)
        pred = np.zeros((h, w), dtype=bool)
        if np.any(sel):
            pred[py[sel], px[sel]] = True
            pred = binary_dilation(pred, iterations=1)
        dist_pred = distance_transform_edt(~pred)
        extra_frac = float(np.sum(vw.mask & ~pred & (dist_pred > silhouette_tol_px)) / mask_area)
        union = int(np.sum(pred | vw.mask))
        iou = float(np.sum(pred & vw.mask) / union) if union > 0 else 1.0
        # Prefer lower uncovered error, breaking ties by higher IoU.
        if (extra_frac < best_extra - 0.002) or (abs(extra_frac - best_extra) <= 0.002 and iou > best_iou + 0.01):
            best_extra = extra_frac
            best_iou = iou
            best_deg = float(deg)
    return best_deg, best_extra, best_iou


def _bbox_of_mask(mask: np.ndarray) -> list[int] | None:
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return None
    return [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]


def _epipolar_edge_support(
    src_vw: ConsistencyView,
    dst_vw: ConsistencyView,
    src_grad: np.ndarray,
    src_inner: np.ndarray,
    dst_grad: np.ndarray,
    dst_inner: np.ndarray,
    vh_pts: np.ndarray,
    vh_occ: np.ndarray,
    lo: np.ndarray,
    step: float,
    grid_n: int,
    dst_vh_depth: np.ndarray,
    *,
    max_samples: int = 180,
) -> tuple[float, np.ndarray]:
    """Measure how well strong internal edges in src_vw are supported along visible VH epipolar segments in dst_vw."""
    h, w = src_vw.camera.height, src_vw.camera.width
    dh, dw = dst_vw.camera.height, dst_vw.camera.width
    conflict_map = np.zeros((dh, dw), dtype=np.float32)

    if not np.any(src_inner) or not np.any(vh_occ):
        return 1.0, conflict_map
    vals = src_grad[src_inner]
    thresh = max(0.18, float(np.percentile(vals, 85)))
    strong = src_inner & (src_grad >= thresh)
    ys, xs = np.where(strong)
    if len(xs) < 12:
        return 1.0, conflict_map

    # Deterministic subsample across strong internal edge pixels.
    stride = max(1, len(xs) // max_samples)
    xs = xs[::stride][:max_samples]
    ys = ys[::stride][:max_samples]

    # Build 3D ray samples through the Visual Hull for each strong internal pixel in src_vw.
    occ_grid = vh_occ.reshape(grid_n, grid_n, grid_n)
    o_src = _cam_pos(src_vw.camera)
    r_c2w = src_vw.camera.camera_to_world[:3, :3]
    occ_pts = vh_pts[vh_occ]
    dists_to_vh = np.linalg.norm(occ_pts - o_src, axis=1)
    t_min = max(src_vw.camera.near, float(dists_to_vh.min()) - step)
    t_max = float(dists_to_vh.max()) + step
    n_steps = max(48, grid_n)
    ts = np.linspace(t_min, t_max, n_steps, dtype=np.float64)

    # Pre-dilate strong gradient in dst for +/- 3 px epipolar band tolerance.
    dst_vals = dst_grad[dst_inner] if np.any(dst_inner) else np.array([0.0])
    dst_thresh = max(0.10, float(np.percentile(dst_vals, 65))) if len(dst_vals) else 0.10
    dst_edge_band = binary_dilation(dst_inner & (dst_grad >= dst_thresh), iterations=3)

    visible_tested = 0
    supported = 0
    for x, y in zip(xs, ys):
        ray_cam = np.array([
            ((float(x) + 0.5) - src_vw.camera.cx) / src_vw.camera.fx,
            -((float(y) + 0.5) - src_vw.camera.cy) / src_vw.camera.fy,
            -1.0,
        ], dtype=np.float64)
        ray_cam /= np.linalg.norm(ray_cam)
        ray_w = r_c2w @ ray_cam
        ray_pts = o_src[None, :] + ts[:, None] * ray_w[None, :]
        ijk = np.floor((ray_pts - lo) / step).astype(np.int64)
        in_g = np.all((ijk >= 0) & (ijk < grid_n), axis=1)
        hit = np.zeros(len(ray_pts), dtype=bool)
        ig = np.flatnonzero(in_g)
        if len(ig):
            hit[ig] = occ_grid[ijk[ig, 0], ijk[ig, 1], ijk[ig, 2]]
        hit_idx = np.flatnonzero(hit)
        if len(hit_idx) == 0:
            continue
        # Take the front-exposed surface segment visible from src (first ~30% of hull thickness).
        front_end = hit_idx[0] + max(2, int(math.ceil(0.30 * len(hit_idx))))
        seg_pts = ray_pts[hit_idx[0]:min(front_end, hit_idx[-1] + 1)]
        uv_d, d_d, in_f = project_points(seg_pts, dst_vw.camera)
        px_d = np.floor(uv_d[:, 0]).astype(np.int64)
        py_d = np.floor(uv_d[:, 1]).astype(np.int64)
        ok_d = in_f & (px_d >= 0) & (px_d < dw) & (py_d >= 0) & (py_d < dh)
        if not np.any(ok_d):
            continue
        px_v, py_v, d_v = px_d[ok_d], py_d[ok_d], d_d[ok_d]
        # Keep only points actually visible (not occluded by the Visual Hull) in dst_vw.
        z_ref = dst_vh_depth[py_v, px_v]
        vis = np.isfinite(z_ref) & (d_v <= z_ref + step * 3.5)
        if not np.any(vis):
            continue
        visible_tested += 1
        if np.any(dst_edge_band[py_v[vis], px_v[vis]]):
            supported += 1
        else:
            conflict_map[py_v[vis], px_v[vis]] += 1.0

    if visible_tested < 8:
        return 1.0, conflict_map
    return float(supported / visible_tested), conflict_map


def _orthogonal_asymmetry_and_support(
    vw_a: ConsistencyView,
    vw_b: ConsistencyView,
    orth_views: list[tuple[int, ConsistencyView]],
    grads: list[np.ndarray],
    inners: list[np.ndarray],
    idx_a: int,
    idx_b: int,
    vh_pts: np.ndarray,
    vh_occ: np.ndarray,
    lo: np.ndarray,
    step: float,
    grid_n: int,
    vh_depths: list[np.ndarray],
) -> dict[str, Any]:
    """Use orthogonal views to measure left/right asymmetry between opposite views A & B and pick culprit."""
    axis_ab = _cam_pos(vw_a.camera) - _cam_pos(vw_b.camera)
    axis_ab /= max(float(np.linalg.norm(axis_ab)), 1e-12)

    asym_scores: list[float] = []
    supp_a_list: list[float] = []
    supp_b_list: list[float] = []

    for idx_o, vw_o in orth_views:
        # Project axis_ab into orthogonal camera's image X direction to split side A vs side B.
        right_o = np.asarray(vw_o.camera.camera_to_world[:3, 0], dtype=np.float64)
        if abs(float(np.dot(right_o, axis_ab))) > 0.5:
            m = vw_o.mask
            ys, xs = np.where(m)
            if len(xs) >= 32:
                cx_obj = int(round(float(xs.mean())))
                half = min(cx_obj, vw_o.camera.width - 1 - cx_obj)
                if half >= 12:
                    left_m = m[:, cx_obj - half:cx_obj]
                    right_m = m[:, cx_obj:cx_obj + half][:, ::-1]
                    left_g = grads[idx_o][:, cx_obj - half:cx_obj]
                    right_g = grads[idx_o][:, cx_obj:cx_obj + half][:, ::-1]
                    union = int(np.sum(left_m | right_m))
                    sil_asym = 1.0 - (float(np.sum(left_m & right_m)) / union if union else 1.0)
                    common = left_m & right_m
                    edge_asym = 1.0 - max(0.0, _zncc(left_g[common], right_g[common])) if np.sum(common) > 32 else sil_asym
                    asym_scores.append(max(sil_asym, edge_asym))

        sa1, _ = _epipolar_edge_support(
            vw_a, vw_o, grads[idx_a], inners[idx_a], grads[idx_o], inners[idx_o],
            vh_pts, vh_occ, lo, step, grid_n, vh_depths[idx_o], max_samples=120,
        )
        sa2, _ = _epipolar_edge_support(
            vw_o, vw_a, grads[idx_o], inners[idx_o], grads[idx_a], inners[idx_a],
            vh_pts, vh_occ, lo, step, grid_n, vh_depths[idx_a], max_samples=120,
        )
        sb1, _ = _epipolar_edge_support(
            vw_b, vw_o, grads[idx_b], inners[idx_b], grads[idx_o], inners[idx_o],
            vh_pts, vh_occ, lo, step, grid_n, vh_depths[idx_o], max_samples=120,
        )
        sb2, _ = _epipolar_edge_support(
            vw_o, vw_b, grads[idx_o], inners[idx_o], grads[idx_b], inners[idx_b],
            vh_pts, vh_occ, lo, step, grid_n, vh_depths[idx_b], max_samples=120,
        )
        supp_a_list.append(0.5 * (sa1 + sa2))
        supp_b_list.append(0.5 * (sb1 + sb2))

    # Also check depth-order consistency with orthogonal views when depth_maps are available.
    depth_err_a, depth_err_b = _orth_depth_consistency(vw_a, vw_b, [v for _, v in orth_views])

    return {
        "orthogonal_view_ids": [v.camera.id for _, v in orth_views],
        "asymmetry_score": round(float(np.max(asym_scores)), 4) if asym_scores else 0.0,
        "support_a": round(float(np.mean(supp_a_list)), 4) if supp_a_list else 0.5,
        "support_b": round(float(np.mean(supp_b_list)), 4) if supp_b_list else 0.5,
        "orth_depth_violation_a": round(depth_err_a, 4) if depth_err_a is not None else None,
        "orth_depth_violation_b": round(depth_err_b, 4) if depth_err_b is not None else None,
    }


def _body_anchor_centering_offset(mask: np.ndarray) -> float | None:
    """Measure horizontal offset (px) of mid-height body relative to top/bottom anchor bands."""
    ys, xs = np.where(mask)
    if len(xs) < 64:
        return None
    y0, y1 = int(ys.min()), int(ys.max())
    span = y1 - y0 + 1
    if span < 30:
        return None
    top_band = mask[y0 : y0 + max(4, int(round(0.20 * span))), :]
    bot_band = mask[y1 - max(4, int(round(0.18 * span))) : y1 + 1, :]
    mid_band = mask[y0 + int(round(0.25 * span)) : y0 + int(round(0.75 * span)), :]
    ax = np.concatenate([np.where(top_band)[1], np.where(bot_band)[1]])
    mx = np.where(mid_band)[1]
    if len(ax) < 16 or len(mx) < 16:
        return None
    return float(abs(float(mx.mean()) - float(ax.mean())))


def _localize_mirror_bands(
    vw_a: ConsistencyView,
    vw_b: ConsistencyView,
    luma_a: np.ndarray,
    luma_b: np.ndarray,
    grad_a: np.ndarray,
    grad_b: np.ndarray,
    inner_a: np.ndarray,
    inner_b: np.ndarray,
    orth_views: list[tuple[int, ConsistencyView]],
    grads: list[np.ndarray],
    target_is_b: bool,
) -> tuple[bool, np.ndarray, list[dict[str, Any]]]:
    """Localize internal mirroring by vertical bands so genuine regions (e.g. face/upper body) are preserved.

    Returns (is_localized, target_conflict_mask, band_summaries). When mirroring spans most of the
    subject (no large non-mirrored foreground region), returns is_localized=False so the full view
    remains excluded.
    """
    tgt_mask = vw_b.mask if target_is_b else vw_a.mask
    tgt_inner = inner_b if target_is_b else inner_a
    h, w = tgt_mask.shape
    ys, _ = np.where(tgt_mask)
    if len(ys) < 64:
        return False, tgt_inner.copy(), []
    y_min, y_max = int(ys.min()), int(ys.max())
    span = y_max - y_min + 1
    if span < 36:
        return False, tgt_inner.copy(), []

    axis_ab = _cam_pos(vw_a.camera) - _cam_pos(vw_b.camera)
    axis_ab /= max(float(np.linalg.norm(axis_ab)), 1e-12)
    la_flip = luma_a[:, ::-1]
    ga_flip = grad_a[:, ::-1]
    ia_flip = inner_a[:, ::-1]

    n_bands = 6
    band_h = max(8, int(round(span / n_bands)))
    mirrored_pixels = np.zeros((h, w), dtype=bool)
    distinct_pixels = np.zeros((h, w), dtype=bool)
    summaries: list[dict[str, Any]] = []

    for b in range(n_bands):
        by0 = y_min + int(round(b * span / n_bands))
        by1 = min(y_max + 1, by0 + band_h + 2)
        common = inner_b[by0:by1] & ia_flip[by0:by1]
        n_pix = int(np.sum(common))
        if n_pix < 20:
            continue
        lc = _zncc(luma_b[by0:by1][common], la_flip[by0:by1][common])
        ec = _zncc(grad_b[by0:by1][common], ga_flip[by0:by1][common])
        corr_b = max(lc, ec)

    # Check orthogonal asymmetry in the same vertical band across coherent orthogonal views.
        band_asym_vals: list[float] = []
        for idx_o, vw_o in orth_views:
            right_o = np.asarray(vw_o.camera.camera_to_world[:3, 0], dtype=np.float64)
            if abs(float(np.dot(right_o, axis_ab))) <= 0.5:
                continue
            om = vw_o.mask[by0:by1]
            _, oxs = np.where(om)
            if len(oxs) < 16:
                continue
            cx_o = int(round(float(oxs.mean())))
            half = min(cx_o, vw_o.camera.width - 1 - cx_o)
            if half < 8:
                continue
            lm = om[:, cx_o - half : cx_o]
            rm = om[:, cx_o : cx_o + half][:, ::-1]
            union = int(np.sum(lm | rm))
            sil_a = 1.0 - (float(np.sum(lm & rm)) / union if union else 1.0)
            og = grads[idx_o][by0:by1]
            lg = og[:, cx_o - half : cx_o]
            rg = og[:, cx_o : cx_o + half][:, ::-1]
            c_o = lm & rm
            edg_a = 1.0 - max(0.0, _zncc(lg[c_o], rg[c_o])) if np.sum(c_o) > 16 else sil_a
            band_asym_vals.append(max(sil_a, edg_a))
        band_asym = 1.0 if not band_asym_vals else float(np.min(band_asym_vals))

        is_mir = bool(corr_b >= 0.65 and band_asym >= 0.15)
        is_dist = bool(corr_b < 0.58 or band_asym < 0.15)
        if is_mir:
            mirrored_pixels[by0:by1] |= tgt_mask[by0:by1]
        elif is_dist:
            distinct_pixels[by0:by1] |= tgt_mask[by0:by1]
        summaries.append({
            "band": b,
            "y_range": [by0, by1],
            "luma_corr": round(lc, 4),
            "edge_corr": round(ec, 4),
            "orth_asymmetry": round(band_asym, 4),
            "mirrored": is_mir,
        })

    fg_area = max(int(np.sum(tgt_mask)), 1)
    mir_frac = float(np.sum(mirrored_pixels) / fg_area)
    dist_frac = float(np.sum(distinct_pixels) / fg_area)
    if 0.08 <= mir_frac <= 0.78 and dist_frac >= 0.22:
        return True, mirrored_pixels, summaries
    return False, tgt_inner.copy(), summaries


def _lift_depth_points(vw: ConsistencyView, stride: int = 4) -> np.ndarray:
    if vw.depth_map is None:
        return np.empty((0, 3), dtype=np.float64)
    d = vw.depth_map
    valid = vw.mask & np.isfinite(d) & (d >= vw.camera.near)
    ys, xs = np.where(valid)
    if len(xs) == 0:
        return np.empty((0, 3), dtype=np.float64)
    xs = xs[::stride]
    ys = ys[::stride]
    ds = d[ys, xs].astype(np.float64)
    xc = ((xs + 0.5) - vw.camera.cx) * ds / vw.camera.fx
    yc = -((ys + 0.5) - vw.camera.cy) * ds / vw.camera.fy
    zc = -ds
    pts_c = np.column_stack([xc, yc, zc])
    c2w = vw.camera.camera_to_world
    return pts_c @ c2w[:3, :3].T + c2w[:3, 3]


def _depth_violation_rate(src: ConsistencyView, dst: ConsistencyView, tol_mm: float = 2.0) -> tuple[float, np.ndarray]:
    """Fraction of src depth-lifted 3D points violating dst free-space (landing in front of dst surface)."""
    h, w = dst.camera.height, dst.camera.width
    vmap = np.zeros((h, w), dtype=bool)
    if src.depth_map is None or dst.depth_map is None:
        return 0.0, vmap
    pts = _lift_depth_points(src, stride=3)
    if len(pts) < 16:
        return 0.0, vmap
    uv, d_proj, in_f = project_points(pts, dst.camera)
    px = np.floor(uv[:, 0]).astype(np.int64)
    py = np.floor(uv[:, 1]).astype(np.int64)
    ok = in_f & (px >= 0) & (px < w) & (py >= 0) & (py < h)
    if not np.any(ok):
        return 0.0, vmap
    px, py, d_proj = px[ok], py[ok], d_proj[ok]
    d_dst = dst.depth_map[py, px]
    in_dst_mask = dst.mask[py, px] & np.isfinite(d_dst) & (d_dst >= dst.camera.near)
    # Violation 1: src point falls strictly in front of dst observed surface (free-space violation).
    # Violation 2: src point falls outside dst silhouette altogether (carved away by dst).
    viol_front = in_dst_mask & (d_proj < d_dst - tol_mm)
    viol_bg = ~dst.mask[py, px]
    viol = viol_front | viol_bg
    if np.any(viol):
        vmap[py[viol], px[viol]] = True
    return float(np.mean(viol)), vmap


def _orth_depth_consistency(
    vw_a: ConsistencyView,
    vw_b: ConsistencyView,
    orth_views: list[ConsistencyView],
) -> tuple[float | None, float | None]:
    if not orth_views or vw_a.depth_map is None or vw_b.depth_map is None:
        return None, None
    va, vb = [], []
    for vo in orth_views:
        if vo.depth_map is None:
            continue
        r_a, _ = _depth_violation_rate(vw_a, vo)
        r_o_a, _ = _depth_violation_rate(vo, vw_a)
        r_b, _ = _depth_violation_rate(vw_b, vo)
        r_o_b, _ = _depth_violation_rate(vo, vw_b)
        va.append(0.5 * (r_a + r_o_a))
        vb.append(0.5 * (r_b + r_o_b))
    if not va:
        return None, None
    return float(np.mean(va)), float(np.mean(vb))


def _save_conflict_heatmap(
    vw: ConsistencyView,
    conflict_mask: np.ndarray,
    occluded_mask: np.ndarray,
    out_path: Path,
    conflicts: list[dict[str, Any]],
) -> None:
    """Save diagnostic conflict overlay: green=coherent, yellow=uncertain/occluded, red=conflict."""
    base = vw.rgb.astype(np.float32)
    out = base.copy()
    coherent = vw.mask & ~conflict_mask & ~occluded_mask
    out[coherent] = 0.72 * base[coherent] + 0.28 * np.array([40.0, 210.0, 70.0])
    occ_only = occluded_mask & ~conflict_mask
    out[occ_only] = 0.60 * base[occ_only] + 0.40 * np.array([240.0, 210.0, 30.0])
    out[conflict_mask] = 0.35 * base[conflict_mask] + 0.65 * np.array([245.0, 30.0, 40.0])
    bg = ~vw.mask & ~conflict_mask
    out[bg] = 240.0

    img = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))
    draw = ImageDraw.Draw(img)
    for item in conflicts:
        bb = item.get("bbox_xyxy")
        if bb:
            draw.rectangle(bb, outline=(230, 20, 20), width=2)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def _extract_visual_hull_mesh(
    occ_flat: np.ndarray,
    lo: np.ndarray,
    step: float,
    grid_n: int,
) -> trimesh.Trimesh | None:
    occ_3d = occ_flat.reshape(grid_n, grid_n, grid_n)
    if not np.any(occ_3d):
        return None
    mesh = _voxel_boundary_mesh(occ_3d, lo, step, float(lo[2]) - 10.0)
    # Restore bottom vertices (do not artificially drop Z floor for floating draft hulls) and smooth lightly.
    mesh.merge_vertices()
    try:
        trimesh.smoothing.filter_taubin(mesh, lamb=0.4, nu=-0.42, iterations=4)
    except Exception:
        pass
    return mesh


def _export_2d_fix_guides(
    target_vw: ConsistencyView,
    coherent_views: list[ConsistencyView],
    draft_mesh: trimesh.Trimesh,
    conflict_mask: np.ndarray,
    full_replace: bool,
    out_dir: Path,
) -> dict[str, str]:
    """Reproject coherent 3D draft into target_vw camera: silhouette, depth, normal, clay, RGB, inpaint mask."""
    cam = target_vw.camera
    out_dir.mkdir(parents=True, exist_ok=True)
    render = render_pinhole(draft_mesh, cam, base_color=(185, 190, 196))
    h, w = cam.height, cam.width

    # 1. Silhouette guide
    sil_path = out_dir / "silhouette.png"
    Image.fromarray((render.mask.astype(np.uint8) * 255)).save(sil_path)

    # 2. Clay guide
    clay_path = out_dir / "clay.png"
    Image.fromarray(render.rgb).save(clay_path)

    # 3. Depth guide (normalized 8-bit PNG + exact min/max metadata; closer = brighter like ControlNet Depth)
    depth_path = out_dir / "depth.png"
    depth_img = np.zeros((h, w), dtype=np.uint8)
    d_meta: dict[str, float | None] = {"min_depth": None, "max_depth": None}
    if np.any(render.mask):
        vd = render.depth[render.mask]
        d_min, d_max = float(vd.min()), float(vd.max())
        d_meta = {"min_depth": round(d_min, 5), "max_depth": round(d_max, 5)}
        span = max(d_max - d_min, 1e-6)
        norm_d = 1.0 - (render.depth[render.mask] - d_min) / span
        depth_img[render.mask] = np.clip(np.rint(norm_d * 255.0), 1, 255).astype(np.uint8)
    Image.fromarray(depth_img).save(depth_path)

    # 4. Normal map (camera-space normals mapped [-1, 1] -> [0, 255])
    normal_path = out_dir / "normal.png"
    normal_img = np.full((h, w, 3), 128, dtype=np.uint8)
    normal_img[:, :, 2] = 255
    if np.any(render.mask):
        w2c_rot = cam.world_to_camera[:3, :3]
        fn_c = np.asarray(draft_mesh.face_normals, dtype=np.float64) @ w2c_rot.T
        n_vis = fn_c[render.face_id[render.mask]].copy()
        n_vis[n_vis[:, 2] < 0] *= -1.0
        norms = np.linalg.norm(n_vis, axis=1, keepdims=True)
        n_vis /= np.maximum(norms, 1e-9)
        normal_img[render.mask] = np.clip(np.rint((n_vis * 0.5 + 0.5) * 255.0), 0, 255).astype(np.uint8)
    Image.fromarray(normal_img).save(normal_path)

    # 5. Reprojected RGB from coherent views (back-project rendered depth -> project into best coherent view)
    reproj_path = out_dir / "reproject_rgb.png"
    reproj_rgb = np.full((h, w, 3), 245, dtype=np.uint8)
    if np.any(render.mask) and coherent_views:
        ys, xs = np.where(render.mask)
        ds = render.depth[ys, xs].astype(np.float64)
        pts_c = np.column_stack([
            ((xs + 0.5) - cam.cx) * ds / cam.fx,
            -((ys + 0.5) - cam.cy) * ds / cam.fy,
            -ds,
        ])
        c2w = cam.camera_to_world
        pts_w = pts_c @ c2w[:3, :3].T + c2w[:3, 3]
        fn_w = np.asarray(draft_mesh.face_normals, dtype=np.float64)[render.face_id[ys, xs]]
        best_score = np.full(len(ys), -1.0, dtype=np.float64)
        best_col = np.full((len(ys), 3), 245, dtype=np.uint8)
        for src in coherent_views:
            src_render = render_pinhole(draft_mesh, src.camera)
            uv_s, d_s, in_f = project_points(pts_w, src.camera)
            px_s = np.floor(uv_s[:, 0]).astype(np.int64)
            py_s = np.floor(uv_s[:, 1]).astype(np.int64)
            ok = in_f & (px_s >= 0) & (px_s < src.camera.width) & (py_s >= 0) & (py_s < src.camera.height)
            idx_ok = np.flatnonzero(ok)
            if len(idx_ok) == 0:
                continue
            z_src = src_render.depth[py_s[idx_ok], px_s[idx_ok]]
            vis = np.isfinite(z_src) & (d_s[idx_ok] <= z_src + 1.5) & src.mask[py_s[idx_ok], px_s[idx_ok]]
            idx_v = idx_ok[vis]
            if len(idx_v) == 0:
                continue
            # Prefer coherent view most front-aligned with surface normal.
            to_cam = _cam_pos(src.camera)[None, :] - pts_w[idx_v]
            to_cam /= np.maximum(np.linalg.norm(to_cam, axis=1, keepdims=True), 1e-9)
            score = np.einsum("ij,ij->i", fn_w[idx_v], to_cam)
            better = score > best_score[idx_v]
            upd = idx_v[better]
            if len(upd):
                best_score[upd] = score[better]
                best_col[upd] = src.rgb[py_s[upd], px_s[upd]]
        reproj_rgb[ys, xs] = best_col
    Image.fromarray(reproj_rgb).save(reproj_path)

    # 6. Inpaint mask
    inpaint_path = out_dir / "inpaint_mask.png"
    imask = (render.mask | target_vw.mask) if full_replace else binary_dilation(conflict_mask, iterations=4)
    Image.fromarray((imask.astype(np.uint8) * 255)).save(inpaint_path)

    meta_path = out_dir / "guide_meta.json"
    meta_path.write_text(json.dumps({
        "target_view": target_vw.camera.id,
        "coherent_source_views": [v.camera.id for v in coherent_views],
        "full_replace": full_replace,
        "depth": d_meta,
    }, indent=2), encoding="utf-8")

    return {
        "silhouette": str(sil_path),
        "depth": str(depth_path),
        "normal": str(normal_path),
        "clay": str(clay_path),
        "reproject_rgb": str(reproj_path),
        "inpaint_mask": str(inpaint_path),
        "meta": str(meta_path),
    }


def _downscale_view(vw: ConsistencyView, max_dim: int) -> tuple[ConsistencyView, float, float]:
    """Scale a ConsistencyView down so max(W, H) <= max_dim while preserving exact pinhole geometry."""
    w, h = vw.camera.width, vw.camera.height
    cur_max = max(w, h)
    if cur_max <= max_dim:
        return vw, 1.0, 1.0
    scale = float(max_dim) / float(cur_max)
    nw = max(16, int(round(w * scale)))
    nh = max(16, int(round(h * scale)))
    sx = nw / float(w)
    sy = nh / float(h)

    pil_rgba = Image.fromarray(vw.image_rgba, mode="RGBA").resize((nw, nh), Image.Resampling.BILINEAR)
    rgba_s = np.asarray(pil_rgba, dtype=np.uint8)
    depth_s = None
    if vw.depth_map is not None:
        d_pil = Image.fromarray(vw.depth_map.astype(np.float32), mode="F").resize((nw, nh), Image.Resampling.BILINEAR)
        depth_s = np.asarray(d_pil, dtype=np.float32)

    d = vw.camera.to_dict()
    intr = dict(d["intrinsics"])
    intr["fx"] = float(intr["fx"]) * sx
    intr["fy"] = float(intr["fy"]) * sy
    intr["cx"] = float(intr["cx"]) * sx
    intr["cy"] = float(intr["cy"]) * sy
    d["width"] = nw
    d["height"] = nh
    d["intrinsics"] = intr
    cam_s = PinholeCamera.from_dict(d)
    return ConsistencyView(camera=cam_s, image_rgba=rgba_s, depth_map=depth_s), sx, sy


def _resize_bool_mask(mask: np.ndarray, target_h: int, target_w: int) -> np.ndarray:
    if mask.shape == (target_h, target_w):
        return mask
    pil = Image.fromarray(np.where(mask, 255, 0).astype(np.uint8), mode="L").resize(
        (target_w, target_h), Image.Resampling.NEAREST
    )
    return np.asarray(pil, dtype=np.uint8) >= 128


def check_multiview_consistency(
    views: list[ConsistencyView],
    *,
    policy: str = "report_only",
    grid_n: int = 72,
    out_dir: Path | None = None,
    draft_mesh: trimesh.Trimesh | None = None,
    silhouette_tol_px: float | None = None,
    mirror_edge_corr_thresh: float = 0.62,
    depth_tol_mm: float = 2.0,
    max_analysis_dim: int = 200,
) -> dict[str, Any]:
    """Run 4-level Multi-View Consistency Check across posed RGBA views (+ optional metric depth maps)."""
    if policy not in {"report_only", "mask_or_exclude", "propose_2d_fix"}:
        raise ValueError("policy must be one of report_only, mask_or_exclude, propose_2d_fix")
    n_views = len(views)
    if n_views < 2:
        raise ValueError("Multi-view consistency check requires at least 2 views.")

    orig_views = list(views)
    scaled_triples = [_downscale_view(v, max_analysis_dim) for v in orig_views]
    views = [t[0] for t in scaled_triples]
    scales_xy = [(t[1], t[2]) for t in scaled_triples]

    if silhouette_tol_px is None:
        min_dim = min(min(v.camera.width, v.camera.height) for v in views)
        silhouette_tol_px = max(1.6, (min_dim / max(grid_n, 1)) * 0.85)

    lo, hi = _estimate_subject_bbox(views)
    center = 0.5 * (lo + hi)
    vh_pts, step = _build_voxel_grid(lo, hi, grid_n)

    # Project voxel grid into all views once.
    in_masks = np.zeros((n_views, len(vh_pts)), dtype=bool)
    pxs, pys, depths = [], [], []
    for i, vw in enumerate(views):
        ins, px, py, dp = _project_voxels_in_mask(vh_pts, vw)
        in_masks[i] = ins
        pxs.append(px)
        pys.append(py)
        depths.append(dp)

    votes = in_masks.sum(axis=0)
    vh_all = votes == n_views
    # Fallback relaxed hull if one severely broken view emptied the strict intersection.
    vh_ref = vh_all if int(vh_all.sum()) >= 32 else (votes >= max(2, n_views - 1))

    vh_depths: list[np.ndarray] = []
    for i, vw in enumerate(views):
        _, db = _project_occupied_to_mask(vh_ref, pxs[i], pys[i], depths[i], vw.camera.height, vw.camera.width, vw.camera.near)
        vh_depths.append(db)

    lumas, grads, inners = [], [], []
    for vw in views:
        lu, gr, inn = _internal_gradient(vw)
        lumas.append(lu)
        grads.append(gr)
        inners.append(inn)

    per_view_conflicts: list[list[dict[str, Any]]] = [[] for _ in range(n_views)]
    conflict_masks: list[np.ndarray] = [np.zeros((v.camera.height, v.camera.width), dtype=bool) for v in views]
    occluded_masks: list[np.ndarray] = [np.zeros((v.camera.height, v.camera.width), dtype=bool) for v in views]
    loo_ious: list[float] = []

    # ------------------------------------------------------------------
    # Level 1: Leave-One-Out Ray-Support Attribution & Pose Diagnostics
    # For any mutually consistent object O, O <= VH(ALL), so mask_i <= proj_i(VH(ALL)) always holds
    # (zero false positives even with 3-4 orthogonal perspective views). A silhouette conflict exists
    # iff some view has pixels uncovered by VH(ALL), and removing the culprit k collapses residuals.
    # ------------------------------------------------------------------
    def _uncovered_map(occ_flat: np.ndarray, idx: int) -> tuple[np.ndarray, float, np.ndarray, float]:
        vw_i = views[idx]
        pred, _ = _project_occupied_to_mask(
            occ_flat, pxs[idx], pys[idx], depths[idx], vw_i.camera.height, vw_i.camera.width, vw_i.camera.near
        )
        dist_pred = distance_transform_edt(~pred)
        uncov = vw_i.mask & ~pred & (dist_pred > silhouette_tol_px)
        frac = float(np.sum(uncov) / max(int(np.sum(vw_i.mask)), 1))
        union = int(np.sum(pred | vw_i.mask))
        iou_i = float(np.sum(pred & vw_i.mask) / union) if union else 1.0
        return uncov, frac, pred, iou_i

    base_uncov_fracs: list[float] = []
    for i in range(n_views):
        _, uf, _, _ = _uncovered_map(vh_all, i)
        base_uncov_fracs.append(uf)
    total_base_uncov = sum(base_uncov_fracs)

    loo_pred_masks: list[np.ndarray] = []
    loo_extra_maps: list[np.ndarray] = []
    loo_extra_fracs: list[float] = []
    loo_other_residuals: list[float] = []
    loo_vh_masks: list[np.ndarray] = []

    for k in range(n_views):
        vh_minus_k = (votes - in_masks[k].astype(np.int64)) >= (n_views - 1)
        loo_vh_masks.append(vh_minus_k)
        extra_map, extra_frac, pred_k, iou_k = _uncovered_map(vh_minus_k, k)
        loo_ious.append(iou_k)
        loo_pred_masks.append(pred_k)
        loo_extra_maps.append(extra_map)
        loo_extra_fracs.append(extra_frac)
        # How much uncovered residual remains across the OTHER V-1 views when k is dropped?
        other_res = sum(_uncovered_map(vh_minus_k, j)[1] for j in range(n_views) if j != k)
        loo_other_residuals.append(other_res)

    if total_base_uncov > 0.008:
        # Rank views by how cleanly dropping k explains the multi-view silhouette discrepancy.
        best_k = int(np.argmin(loo_other_residuals))
        # Protect canonical view 0 (front) ONLY on a genuine two-sided LOO tie with its opposite view (back)
        # (never when view 0 has a one-sided missing detail with near-zero extra_frac).
        if best_k == 0 and loo_extra_fracs[0] > 0.008:
            fwd0 = _cam_forward(views[0].camera)
            opp_candidates = [j for j in range(1, n_views) if float(np.dot(fwd0, _cam_forward(views[j].camera))) < -0.75]
            for j_opp in opp_candidates:
                if abs(loo_other_residuals[j_opp] - loo_other_residuals[0]) <= 0.004:
                    off0 = _body_anchor_centering_offset(views[0].mask)
                    offj = _body_anchor_centering_offset(views[j_opp].mask)
                    if off0 is not None and offj is not None and off0 + 1.0 < offj:
                        best_k = j_opp
                        break
        best_drop_gain = total_base_uncov - loo_other_residuals[best_k]
        if best_drop_gain > 0.006:
            # Inspect the culprit view best_k: pose mismatch vs extra detail vs missing detail.
            vw_k = views[best_k]
            vh_mk = loo_vh_masks[best_k]
            extra_map = loo_extra_maps[best_k]
            extra_frac = loo_extra_fracs[best_k]
            # Voxels rescued when k is dropped, projected into k -> exact region missing from k!
            rescued_vox = vh_mk & ~vh_all
            rescued_in_k, _ = _project_occupied_to_mask(
                rescued_vox, pxs[best_k], pys[best_k], depths[best_k],
                vw_k.camera.height, vw_k.camera.width, vw_k.camera.near,
            )
            dist_to_k = distance_transform_edt(~vw_k.mask)
            missing_map = rescued_in_k & ~vw_k.mask & (dist_to_k > silhouette_tol_px)
            miss_frac = float(np.sum(missing_map) / max(int(np.sum(vw_k.mask)), 1))

            est_az, best_extra, best_iou = _pose_azimuth_diagnostic(
                vh_pts[vh_mk], center, vw_k, extra_frac, loo_ious[best_k], silhouette_tol_px
            )
            pose_improved = (
                abs(est_az) >= 10.0
                and (
                    (extra_frac - best_extra) > 0.005
                    or (best_iou - loo_ious[best_k]) > 0.035
                )
            )
            if pose_improved:
                cmap = extra_map | missing_map
                conflict_masks[best_k] |= cmap
                per_view_conflicts[best_k].append({
                    "code": "POSE_MISMATCH",
                    "severity": "conflict",
                    "view_id": vw_k.camera.id,
                    "loo_iou": round(loo_ious[best_k], 4),
                    "estimated_azimuth_error_deg": est_az,
                    "improved_iou_at_est_az": round(best_iou, 4),
                    "bbox_xyxy": _bbox_of_mask(cmap),
                    "detail": f"View '{vw_k.camera.id}' silhouette conflicts with remaining views (IoU={loo_ious[best_k]:.3f}); "
                              f"azimuth shift ~{est_az:+.0f}° raises IoU to {best_iou:.3f} and drops residual from {extra_frac:.3f} to {best_extra:.3f}.",
                })
            else:
                if miss_frac > 0.008:
                    conflict_masks[best_k] |= missing_map
                    per_view_conflicts[best_k].append({
                        "code": "SILHOUETTE_MISSING_DETAIL",
                        "severity": "conflict" if miss_frac > 0.015 else "warning",
                        "view_id": vw_k.camera.id,
                        "area_fraction": round(miss_frac, 4),
                        "bbox_xyxy": _bbox_of_mask(missing_map),
                        "detail": f"Region supported by other {n_views - 1} views is missing in '{vw_k.camera.id}' silhouette.",
                    })
                if extra_frac > 0.008:
                    conflict_masks[best_k] |= extra_map
                    per_view_conflicts[best_k].append({
                        "code": "SILHOUETTE_EXTRA_DETAIL",
                        "severity": "conflict" if extra_frac > 0.015 else "warning",
                        "view_id": vw_k.camera.id,
                        "area_fraction": round(extra_frac, 4),
                        "bbox_xyxy": _bbox_of_mask(extra_map),
                        "detail": f"Extra silhouette protrusion in '{vw_k.camera.id}' lacks support in other views.",
                    })

    # ------------------------------------------------------------------
    # Level 2: Adjacent-View Epipolar Internal-Edge Consistency
    # ------------------------------------------------------------------
    fwds = [_cam_forward(v.camera) for v in views]
    pair_edge_reports: list[dict[str, Any]] = []
    for i in range(n_views):
        for j in range(n_views):
            if i == j:
                continue
            ang_deg = math.degrees(math.acos(float(np.clip(np.dot(fwds[i], fwds[j]), -1.0, 1.0))))
            if 20.0 <= ang_deg <= 115.0:
                supp, cmap_f = _epipolar_edge_support(
                    views[i], views[j], grads[i], inners[i], grads[j], inners[j],
                    vh_pts, vh_ref, lo, step, grid_n, vh_depths[j],
                )
                pair_edge_reports.append({
                    "src": views[i].camera.id, "dst": views[j].camera.id,
                    "angle_deg": round(ang_deg, 1), "epipolar_edge_support": round(supp, 4),
                })
                if supp < 0.45 and np.any(cmap_f > 0):
                    cmask = binary_dilation(cmap_f > 0, iterations=3) & views[j].mask
                    conflict_masks[j] |= cmask
                    per_view_conflicts[j].append({
                        "code": "INTERNAL_EDGE_CONTRADICTION",
                        "severity": "conflict" if supp < 0.30 else "warning",
                        "view_id": views[j].camera.id,
                        "reference_view_id": views[i].camera.id,
                        "epipolar_edge_support": round(supp, 4),
                        "bbox_xyxy": _bbox_of_mask(cmask),
                        "detail": f"Internal contours visible in '{views[i].camera.id}' lack epipolar support in '{views[j].camera.id}' (support={supp:.2f}).",
                    })

    # ------------------------------------------------------------------
    # Level 2-3: Opposite-View (~180 deg) Internal Mirroring Cross-Checked with Orthogonal Views
    # ------------------------------------------------------------------
    opposite_reports: list[dict[str, Any]] = []
    for i in range(n_views):
        for j in range(i + 1, n_views):
            dot_ij = float(np.dot(fwds[i], fwds[j]))
            if dot_ij >= -0.75:
                continue
            vw_a, vw_b = views[i], views[j]
            if vw_a.camera.height != vw_b.camera.height or vw_a.camera.width != vw_b.camera.width:
                continue
            # Flip view A horizontally and compare internal edges + depth order against view B.
            inner_common = inners[j] & inners[i][:, ::-1]
            edge_mirror_corr = _zncc(grads[j][inner_common], grads[i][:, ::-1][inner_common]) if np.sum(inner_common) >= 32 else 0.0
            luma_mirror_corr = _zncc(lumas[j][inner_common], lumas[i][:, ::-1][inner_common]) if np.sum(inner_common) >= 32 else 0.0

            # Depth-order inversion check: remove smooth global convex dome (high-pass depth relief)
            # so a normal convex torso/head does not trigger false mirroring; true mirroring copies
            # high-frequency relief depth as well as internal edges instead of inverting front/back!
            depth_mirror_corr: float | None = None
            depth_neg_thickness_rate: float | None = None
            if vw_a.depth_map is not None and vw_b.depth_map is not None:
                da_flip = vw_a.depth_map[:, ::-1]
                db = vw_b.depth_map
                valid_d = inner_common & np.isfinite(da_flip) & np.isfinite(db) & (da_flip > 0) & (db > 0)
                if np.sum(valid_d) >= 32:
                    # High-pass relief residual inside valid interior.
                    da_fill = np.where(valid_d, da_flip, float(np.median(da_flip[valid_d])))
                    db_fill = np.where(valid_d, db, float(np.median(db[valid_d])))
                    da_hp = da_fill - gaussian_filter(da_fill, sigma=5.0)
                    db_hp = db_fill - gaussian_filter(db_fill, sigma=5.0)
                    depth_mirror_corr = _zncc(db_hp[valid_d], da_hp[valid_d])
                    dist_ab = float(np.linalg.norm(_cam_pos(vw_a.camera) - _cam_pos(vw_b.camera)))
                    neg_thick = (da_flip[valid_d] + db[valid_d]) > (dist_ab + depth_tol_mm)
                    depth_neg_thickness_rate = float(np.mean(neg_thick))
                    if depth_neg_thickness_rate > 0.05:
                        neg_map = np.zeros_like(inner_common)
                        neg_map[valid_d] = neg_thick
                        conflict_masks[i] |= neg_map[:, ::-1]
                        conflict_masks[j] |= neg_map
                        for idx_t, v_t, nmap in ((i, vw_a, neg_map[:, ::-1]), (j, vw_b, neg_map)):
                            per_view_conflicts[idx_t].append({
                                "code": "DEPTH_OCCLUSION_CONTRADICTION",
                                "severity": "conflict",
                                "view_id": v_t.camera.id,
                                "opposite_view_id": vw_b.camera.id if idx_t == i else vw_a.camera.id,
                                "negative_thickness_rate": round(depth_neg_thickness_rate, 4),
                                "bbox_xyxy": _bbox_of_mask(nmap),
                                "detail": f"Opposite views '{vw_a.camera.id}' and '{vw_b.camera.id}' imply negative thickness "
                                          f"(front/back depth inversion on {depth_neg_thickness_rate*100:.1f}% of interior).",
                            })

            # Cross-check with orthogonal views (~90 deg from both A and B).
            orth = [(k, views[k]) for k in range(n_views)
                    if k not in (i, j) and abs(float(np.dot(fwds[k], fwds[i]))) < 0.40]
            orth_info = _orthogonal_asymmetry_and_support(
                vw_a, vw_b, orth, grads, inners, i, j, vh_pts, vh_ref, lo, step, grid_n, vh_depths
            )

            # Opposite-silhouette pose mismatch check (catches ~15-20 deg azimuth drift even when
            # 4-view Visual Hull intersection hides a slightly wider 3/4 silhouette inside orthogonal cones).
            from u1tools.eval3d import contour_metrics as _cm_2d

            opp_sil = _cm_2d(vw_a.mask, vw_b.mask[:, ::-1])
            opp_pose_flag = (
                opp_sil.get("max_px") is not None
                and opp_sil["iou"] < 0.955
                and (
                    opp_sil["max_norm_subject"] > 0.04
                    or (opp_sil["p95_norm_subject"] > 0.015 and opp_sil["max_norm_subject"] > 0.020)
                )
            )
            if opp_pose_flag:
                supp_diff = abs(orth_info["support_a"] - orth_info["support_b"])
                if supp_diff > 0.03:
                    bad_idx = i if orth_info["support_a"] < orth_info["support_b"] else j
                elif i == 0:
                    # Canonical primary front view (index 0): orthogonal side views cannot observe X-axis shifts
                    # between front and back, so check mid-body centering vs top/bottom anchors and protect view 0
                    # on near-ties unless view 0 is clearly the uncentered outlier.
                    off_a = _body_anchor_centering_offset(vw_a.mask)
                    off_b = _body_anchor_centering_offset(vw_b.mask)
                    if off_a is not None and off_b is not None and off_a > off_b + 1.5:
                        bad_idx = i
                    else:
                        bad_idx = j
                elif supp_diff > 0.008:
                    bad_idx = i if orth_info["support_a"] < orth_info["support_b"] else j
                else:
                    # Break near-tie using azimuth-shift IoU improvement against the remaining views' hull.
                    _, _, iou_i = _pose_azimuth_diagnostic(
                        vh_pts[loo_vh_masks[i]], center, vw_a, loo_extra_fracs[i], loo_ious[i], silhouette_tol_px,
                    )
                    _, _, iou_j = _pose_azimuth_diagnostic(
                        vh_pts[loo_vh_masks[j]], center, vw_b, loo_extra_fracs[j], loo_ious[j], silhouette_tol_px,
                    )
                    bad_idx = i if (iou_i - loo_ious[i]) >= (iou_j - loo_ious[j]) else j
                if not any(c["code"] in {"POSE_MISMATCH", "SILHOUETTE_SHIFT_CONFLICT"} for c in per_view_conflicts[bad_idx]):
                    vw_bad = views[bad_idx]
                    opp_ref_mask = vw_b.mask[:, ::-1] if bad_idx == i else vw_a.mask[:, ::-1]
                    est_az, _, best_iou = _pose_azimuth_diagnostic(
                        vh_pts[loo_vh_masks[bad_idx]], center, vw_bad,
                        loo_extra_fracs[bad_idx], loo_ious[bad_idx], silhouette_tol_px,
                    )
                    diff_m = vw_bad.mask ^ opp_ref_mask
                    # Check whether a canonical front/back pair has aligned top & bottom anchors while only
                    # the mid-body shifted laterally (common in hand-drawn/AI turnaround back panels).
                    ys_b, _ = np.where(vw_bad.mask | opp_ref_mask)
                    localized_shift = False
                    if i == 0 and len(ys_b) >= 64 and abs(est_az) < 10.0:
                        y0_s, y1_s = int(ys_b.min()), int(ys_b.max())
                        sp_s = y1_s - y0_s + 1
                        if sp_s >= 36:
                            top_u = int(np.sum((vw_bad.mask | opp_ref_mask)[y0_s : y0_s + int(0.18 * sp_s)]))
                            top_i = int(np.sum((vw_bad.mask & opp_ref_mask)[y0_s : y0_s + int(0.18 * sp_s)]))
                            bot_u = int(np.sum((vw_bad.mask | opp_ref_mask)[y1_s - int(0.14 * sp_s) : y1_s + 1]))
                            bot_i = int(np.sum((vw_bad.mask & opp_ref_mask)[y1_s - int(0.14 * sp_s) : y1_s + 1]))
                            top_iou = top_i / top_u if top_u > 0 else 0.0
                            bot_iou = bot_i / bot_u if bot_u > 0 else 0.0
                            if top_iou >= 0.80 and bot_iou >= 0.85:
                                localized_shift = True
                                mid_band = np.zeros_like(diff_m)
                                mid_band[y0_s + int(0.20 * sp_s) : y1_s - int(0.14 * sp_s), :] = True
                                diff_m = binary_dilation(diff_m & mid_band, iterations=3) & (vw_bad.mask | opp_ref_mask)

                    conflict_masks[bad_idx] |= diff_m
                    if localized_shift:
                        per_view_conflicts[bad_idx].append({
                            "code": "SILHOUETTE_SHIFT_CONFLICT",
                            "severity": "conflict",
                            "localized": True,
                            "view_id": vw_bad.camera.id,
                            "opposite_view_id": vw_b.camera.id if bad_idx == i else vw_a.camera.id,
                            "opposite_silhouette_iou": opp_sil["iou"],
                            "opposite_contour_max_px": opp_sil["max_px"],
                            "bbox_xyxy": _bbox_of_mask(diff_m),
                            "detail": (
                                f"Mid-body silhouette in '{vw_bad.camera.id}' shifts relative to aligned anchors of "
                                f"'{vw_b.camera.id if bad_idx == i else vw_a.camera.id}' (IoU={opp_sil['iou']:.3f}); "
                                f"localized regional confidence mask recommended."
                            ),
                        })
                    else:
                        per_view_conflicts[bad_idx].append({
                            "code": "POSE_MISMATCH",
                            "severity": "conflict",
                            "view_id": vw_bad.camera.id,
                            "opposite_view_id": vw_b.camera.id if bad_idx == i else vw_a.camera.id,
                            "opposite_silhouette_iou": opp_sil["iou"],
                            "opposite_contour_max_px": opp_sil["max_px"],
                            "estimated_azimuth_error_deg": est_az,
                            "improved_iou_at_est_az": round(best_iou, 4),
                            "orthogonal_support_diff": round(supp_diff, 4),
                            "bbox_xyxy": _bbox_of_mask(diff_m),
                            "detail": (
                                f"Opposite silhouettes '{vw_a.camera.id}' vs flip_x('{vw_b.camera.id}') disagree "
                                f"(IoU={opp_sil['iou']:.3f}, max={opp_sil['max_px']:.1f}px) and orthogonal epipolar support "
                                f"pinpoints '{vw_bad.camera.id}' ({orth_info['support_a']:.2f} vs {orth_info['support_b']:.2f})."
                            ),
                        })

            # Mirroring triggers when internal contours AND/OR high-pass depth relief stay equal after flip_x
            # on a subject that orthogonal views confirm is asymmetric across the A/B plane.
            depth_hp_mirrored = depth_mirror_corr is not None and depth_mirror_corr > 0.65
            asymmetric_confirmed = orth_info["asymmetry_score"] > 0.12
            mirror_detected = asymmetric_confirmed and (
                edge_mirror_corr > mirror_edge_corr_thresh
                or (luma_mirror_corr > 0.80 and edge_mirror_corr > 0.45)
                or (depth_hp_mirrored and edge_mirror_corr > 0.40)
            )

            culprit_idx: int | None = None
            culprit_reason = ""
            if mirror_detected:
                # Decide culprit using orthogonal views (epipolar support + optional depth consistency).
                sa, sb = orth_info["support_a"], orth_info["support_b"]
                da_v, db_v = orth_info["orth_depth_violation_a"], orth_info["orth_depth_violation_b"]
                if da_v is not None and db_v is not None and abs(da_v - db_v) > 0.05:
                    culprit_idx = i if da_v > db_v else j
                    culprit_reason = f"orthogonal depth violation ({vw_a.camera.id}={da_v:.3f} vs {vw_b.camera.id}={db_v:.3f})"
                elif abs(sa - sb) > 0.04:
                    culprit_idx = i if sa < sb else j
                    culprit_reason = f"orthogonal epipolar support ({vw_a.camera.id}={sa:.3f} vs {vw_b.camera.id}={sb:.3f})"
                else:
                    # Tie-break by leave-one-out silhouette IoU.
                    if abs(loo_ious[i] - loo_ious[j]) > 0.01:
                        culprit_idx = i if loo_ious[i] < loo_ious[j] else j
                        culprit_reason = f"LOO silhouette IoU ({vw_a.camera.id}={loo_ious[i]:.3f} vs {vw_b.camera.id}={loo_ious[j]:.3f})"

                targets = [culprit_idx] if culprit_idx is not None else [i, j]
                for idx_c in targets:
                    loc_mir, cm, band_summaries = _localize_mirror_bands(
                        vw_a, vw_b, lumas[i], lumas[j], grads[i], grads[j],
                        inners[i], inners[j], orth, grads, target_is_b=(idx_c == j),
                    )
                    conflict_masks[idx_c] |= cm
                    per_view_conflicts[idx_c].append({
                        "code": "INTERNAL_MIRROR_CONFLICT",
                        "severity": "conflict",
                        "localized": loc_mir,
                        "view_id": views[idx_c].camera.id,
                        "opposite_view_id": vw_b.camera.id if idx_c == i else vw_a.camera.id,
                        "edge_mirror_corr": round(edge_mirror_corr, 4),
                        "luma_mirror_corr": round(luma_mirror_corr, 4),
                        "depth_mirror_corr": round(depth_mirror_corr, 4) if depth_mirror_corr is not None else None,
                        "orthogonal_asymmetry": orth_info["asymmetry_score"],
                        "culprit_attribution": views[culprit_idx].camera.id if culprit_idx is not None else "ambiguous",
                        "culprit_reason": culprit_reason or "orthogonal views could not break tie",
                        "mirrored_bands": band_summaries,
                        "bbox_xyxy": _bbox_of_mask(cm),
                        "detail": (
                            f"Opposite views '{vw_a.camera.id}' vs flip_x('{vw_b.camera.id}') preserve internal contours/depth "
                            f"instead of inverting across asymmetric side (edge_corr={edge_mirror_corr:.2f}, "
                            f"depth_corr={depth_mirror_corr}, localized={loc_mir}); "
                            f"culprit={views[culprit_idx].camera.id if culprit_idx is not None else 'ambiguous'}."
                        ),
                    })

            opposite_reports.append({
                "view_a": vw_a.camera.id,
                "view_b": vw_b.camera.id,
                "edge_mirror_corr": round(edge_mirror_corr, 4),
                "luma_mirror_corr": round(luma_mirror_corr, 4),
                "depth_mirror_corr": round(depth_mirror_corr, 4) if depth_mirror_corr is not None else None,
                "negative_thickness_rate": round(depth_neg_thickness_rate, 4) if depth_neg_thickness_rate is not None else None,
                "orthogonal_check": orth_info,
                "mirror_conflict_detected": mirror_detected,
                "culprit_view": views[culprit_idx].camera.id if (mirror_detected and culprit_idx is not None) else None,
            })

    # ------------------------------------------------------------------
    # Level 3: Adjacent-View Free-Space / Depth-Order Check (when depth maps exist)
    # ------------------------------------------------------------------
    for i in range(n_views):
        if views[i].depth_map is None:
            continue
        for j in range(n_views):
            if i == j or views[j].depth_map is None:
                continue
            ang_deg = math.degrees(math.acos(float(np.clip(np.dot(fwds[i], fwds[j]), -1.0, 1.0))))
            if 20.0 <= ang_deg <= 115.0:
                rate, vmap = _depth_violation_rate(views[i], views[j], tol_mm=depth_tol_mm)
                if rate > 0.12:
                    cm = binary_dilation(vmap, iterations=2)
                    conflict_masks[j] |= cm
                    per_view_conflicts[j].append({
                        "code": "DEPTH_OCCLUSION_CONTRADICTION",
                        "severity": "conflict" if rate > 0.20 else "warning",
                        "view_id": views[j].camera.id,
                        "reference_view_id": views[i].camera.id,
                        "free_space_violation_rate": round(rate, 4),
                        "bbox_xyxy": _bbox_of_mask(cm),
                        "detail": f"Depth map from '{views[i].camera.id}' violates free-space/occlusion in '{views[j].camera.id}' ({rate*100:.1f}%).",
                    })

    # ------------------------------------------------------------------
    # Level 4: Scoring, Mitigation Decisions, Conflict Maps & 2D Fix Guides
    # ------------------------------------------------------------------
    view_reports: list[dict[str, Any]] = []
    excluded_indices: set[int] = set()
    masked_indices: set[int] = set()

    for k, vw in enumerate(views):
        orig_vw = orig_views[k]
        sx, sy = scales_xy[k]
        confs = per_view_conflicts[k]
        if sx != 1.0 or sy != 1.0:
            for c in confs:
                if c.get("bbox_xyxy"):
                    x0, y0, x1, y1 = c["bbox_xyxy"]
                    c["bbox_xyxy"] = [
                        int(round(x0 / sx)),
                        int(round(y0 / sy)),
                        min(orig_vw.camera.width - 1, int(round(x1 / sx))),
                        min(orig_vw.camera.height - 1, int(round(y1 / sy))),
                    ]
        hard_confs = [c for c in confs if c["severity"] == "conflict"]
        codes = {c["code"] for c in hard_confs}
        mirror_confs = [c for c in hard_confs if c["code"] == "INTERNAL_MIRROR_CONFLICT"]
        mirror_is_global = any(not c.get("localized") for c in mirror_confs)
        has_localized_region = any(bool(c.get("localized")) for c in hard_confs)
        area = max(int(np.sum(vw.mask)), 1)
        conflict_frac = float(np.sum(conflict_masks[k]) / area)
        score = max(0.0, min(1.0, loo_ious[k] * (1.0 - min(0.95, conflict_frac))))
        if mirror_is_global or "POSE_MISMATCH" in codes:
            score = min(score, 0.25)

        if "POSE_MISMATCH" in codes or mirror_is_global:
            action = "exclude_view"
            excluded_indices.add(k)
        elif has_localized_region and conflict_frac <= 0.70:
            action = "mask_region"
            masked_indices.add(k)
        elif conflict_frac > 0.25:
            action = "exclude_view"
            excluded_indices.add(k)
        elif confs and conflict_frac > 0.005:
            action = "mask_region"
            masked_indices.add(k)
        else:
            action = "keep"

        cmask_orig = _resize_bool_mask(conflict_masks[k], orig_vw.camera.height, orig_vw.camera.width)
        omask_orig = _resize_bool_mask(occluded_masks[k], orig_vw.camera.height, orig_vw.camera.width)

        cmap_path = None
        conf_mask_path = None
        if out_dir is not None:
            cp = out_dir / "conflict_maps" / f"{orig_vw.camera.id}_conflict.png"
            _save_conflict_heatmap(orig_vw, cmask_orig, omask_orig, cp, confs)
            cmap_path = str(cp)

            if policy in {"mask_or_exclude", "propose_2d_fix"}:
                cm_dir = out_dir / "confidence_masks"
                cm_dir.mkdir(parents=True, exist_ok=True)
                if action == "exclude_view":
                    conf_arr = np.zeros((orig_vw.camera.height, orig_vw.camera.width), dtype=np.uint8)
                elif action == "mask_region":
                    # Smooth feathered confidence mask (0 in conflict zone, 255 in coherent pixels).
                    dil_iter = max(3, int(round(3.0 / max(min(sx, sy), 0.1))))
                    sig = max(2.0, 2.0 / max(min(sx, sy), 0.1))
                    soft = 1.0 - gaussian_filter(binary_dilation(cmask_orig, iterations=dil_iter).astype(np.float32), sigma=sig)
                    conf_arr = np.clip(np.rint(soft * 255.0), 0, 255).astype(np.uint8)
                else:
                    conf_arr = np.full((orig_vw.camera.height, orig_vw.camera.width), 255, dtype=np.uint8)
                cmp = cm_dir / f"{orig_vw.camera.id}_conf.png"
                Image.fromarray(conf_arr).save(cmp)
                conf_mask_path = str(cmp)

        view_reports.append({
            "view_id": orig_vw.camera.id,
            "loo_silhouette_iou": round(loo_ious[k], 4),
            "conflict_area_fraction": round(conflict_frac, 4),
            "consistency_score": round(score, 4),
            "recommended_action": action,
            "applied_action": action if policy != "report_only" else "report_only",
            "conflicts": confs,
            "conflict_map_png": cmap_path,
            "confidence_mask_png": conf_mask_path,
        })

    # Optional propose_2d_fix: build 3D draft from coherent views only and export guides into conflicting cameras.
    fix_guides: dict[str, Any] = {}
    if policy == "propose_2d_fix" and out_dir is not None and (excluded_indices or masked_indices):
        coherent_idx = [i for i in range(n_views) if i not in excluded_indices]
        if len(coherent_idx) >= 1:
            if draft_mesh is not None:
                hull_mesh = draft_mesh
            else:
                coh_votes = in_masks[coherent_idx].sum(axis=0)
                coh_occ = coh_votes == len(coherent_idx)
                if int(coh_occ.sum()) < 16:
                    coh_occ = coh_votes >= max(1, len(coherent_idx) - 1)
                hull_mesh = _extract_visual_hull_mesh(coh_occ, lo, step, grid_n)
            if hull_mesh is not None:
                coherent_vws = [orig_views[i] for i in coherent_idx]
                for idx_t in sorted(excluded_indices | masked_indices):
                    vid = orig_views[idx_t].camera.id
                    srcs = [orig_views[i] for i in coherent_idx if i != idx_t] or coherent_vws
                    cm_orig = _resize_bool_mask(conflict_masks[idx_t], orig_views[idx_t].camera.height, orig_views[idx_t].camera.width)
                    fix_guides[vid] = _export_2d_fix_guides(
                        orig_views[idx_t], srcs, hull_mesh, cm_orig,
                        full_replace=(idx_t in excluded_indices),
                        out_dir=out_dir / "fix_guides" / vid,
                    )

    all_conflicts = [c for vr in view_reports for c in vr["conflicts"]]
    hard_conflicts = [c for c in all_conflicts if c["severity"] == "conflict"]
    report = {
        "ok": True,
        "tool": "u1-mv-check",
        "policy": policy,
        "consistent": len(hard_conflicts) == 0,
        "view_count": n_views,
        "coherent_views": [views[i].camera.id for i in range(n_views) if i not in excluded_indices],
        "excluded_views": [views[i].camera.id for i in sorted(excluded_indices)],
        "masked_views": [views[i].camera.id for i in sorted(masked_indices)],
        "conflict_count": len(all_conflicts),
        "hard_conflict_count": len(hard_conflicts),
        "conflict_codes": sorted({c["code"] for c in all_conflicts}),
        "views": view_reports,
        "opposite_pairs": opposite_reports,
        "adjacent_pairs": pair_edge_reports,
        "fix_guides": fix_guides,
    }
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "consistency_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    p = argparse.ArgumentParser(prog="u1 mv-check", allow_abbrev=False)
    p.add_argument("manifest", type=Path, help="P0/P1 camera manifest JSON with image_path entries")
    p.add_argument("-d", "--out-dir", type=Path, default=None)
    p.add_argument("--policy", choices=("report_only", "mask_or_exclude", "propose_2d_fix"), default="report_only")
    p.add_argument("--grid-n", type=int, default=72)
    p.add_argument("--draft-mesh", type=Path, default=None, help="optional coherent 3D draft mesh for propose_2d_fix")
    args = p.parse_args(argv)
    try:
        mpath = args.manifest.resolve()
        cameras, _ = load_eval3d_manifest(mpath)
        views: list[ConsistencyView] = []
        for cam in cameras:
            if not cam.image_path:
                raise ValueError(f"Camera '{cam.id}' has no image_path in {mpath.name}")
            ip = Path(cam.image_path)
            if not ip.is_absolute():
                ip = mpath.parent / ip
            with Image.open(ip) as im:
                rgba = np.asarray(im.convert("RGBA"), dtype=np.uint8)
            views.append(ConsistencyView(camera=cam, image_rgba=rgba))
        draft = load_mesh(args.draft_mesh.resolve()) if args.draft_mesh else None
        return emit(check_multiview_consistency(
            views, policy=args.policy, grid_n=args.grid_n, out_dir=args.out_dir, draft_mesh=draft,
        ))
    except Exception as exc:
        return emit({"ok": False, "tool": "u1-mv-check", "error": str(exc)})
