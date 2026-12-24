"""Harness-agnostic VLM spatial grounding (coordinate-grid crops) -> exact 3D coordinates.

Works with ANY frontier agent harness (Antigravity/Gemini, Codex/GPT, Claude, Astra)
without external VLM API keys:
  1. Generate zoomed high-res crops overlaid with calibrated pixel coordinate grids.
  2. The active agent inspects the PNGs directly and writes a strict JSON of 2D points.
  3. This module triangulates multi-view 2D points into metric 3D coordinates (DLT)
     with per-view epipolar reprojection error checks, or ray-casts 2D points directly
     onto any mesh pinhole depth buffer to obtain exact 3D surface anchors & deltas.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import trimesh

from u1tools.eval3d import PinholeCamera, RenderResult, project_points, render_pinhole


def _load_font(size: int = 14) -> ImageFont.ImageFont:
    for name in ("consola.ttf", "arial.ttf", "DejaVuSansMono.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def make_grid_crop(
    image_path: Path | np.ndarray,
    out_path: Path,
    *,
    crop_box: tuple[int, int, int, int] | None = None,
    upscale: int = 2,
    major_step_px: int = 20,
    minor_step_px: int = 5,
    title: str = "",
    overlay_points: dict[str, tuple[float, float]] | None = None,
    point_color: tuple[int, int, int] = (230, 30, 170),
) -> dict[str, Any]:
    """Render a zoomed image crop with calibrated ORIGINAL-IMAGE pixel coordinate axes.

    Labels on the left and top borders always show original image (u, v) pixel coordinates,
    so any VLM reading ticks directly outputs exact original-image pixel coordinates.
    """
    if isinstance(image_path, np.ndarray):
        arr = image_path
        if arr.ndim == 2:
            arr = np.stack([arr] * 3, axis=-1)
        elif arr.shape[2] == 4:
            # Composite RGBA over light neutral gray for high contrast.
            a = arr[:, :, 3:4].astype(np.float32) / 255.0
            rgb = arr[:, :, :3].astype(np.float32) * a + 245.0 * (1.0 - a)
            arr = np.clip(rgb, 0, 255).astype(np.uint8)
        img = Image.fromarray(arr, mode="RGB")
    else:
        with Image.open(image_path) as im:
            if im.mode == "RGBA":
                arr = np.asarray(im, dtype=np.uint8)
                a = arr[:, :, 3:4].astype(np.float32) / 255.0
                rgb = arr[:, :, :3].astype(np.float32) * a + 245.0 * (1.0 - a)
                img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), mode="RGB")
            else:
                img = im.convert("RGB")

    w_orig, h_orig = img.size
    if crop_box is None:
        x0, y0, x1, y1 = 0, 0, w_orig, h_orig
    else:
        x0 = max(0, int(crop_box[0]))
        y0 = max(0, int(crop_box[1]))
        x1 = min(w_orig, int(crop_box[2]))
        y1 = min(h_orig, int(crop_box[3]))

    cropped = img.crop((x0, y0, x1, y1))
    cw, ch = cropped.size
    scale = max(1, int(upscale))
    zoomed = cropped.resize((cw * scale, ch * scale), Image.Resampling.BICUBIC)

    margin_l, margin_t, margin_r, margin_b = 54, 48, 20, 20
    canvas = Image.new("RGB", (cw * scale + margin_l + margin_r, ch * scale + margin_t + margin_b), (250, 250, 250))
    canvas.paste(zoomed, (margin_l, margin_t))
    draw = ImageDraw.Draw(canvas, "RGBA")
    font = _load_font(12)
    font_title = _load_font(14)

    if title:
        draw.text((margin_l, 4), f"{title}  [orig u:{x0}..{x1}, v:{y0}..{y1}]", fill=(20, 20, 20), font=font_title)

    # Minor grid lines
    if minor_step_px > 0:
        u_start = int(math.ceil(x0 / minor_step_px) * minor_step_px)
        for u in range(u_start, x1 + 1, minor_step_px):
            gx = margin_l + int(round((u - x0) * scale))
            draw.line([(gx, margin_t), (gx, margin_t + ch * scale)], fill=(0, 140, 220, 45), width=1)
        v_start = int(math.ceil(y0 / minor_step_px) * minor_step_px)
        for v in range(v_start, y1 + 1, minor_step_px):
            gy = margin_t + int(round((v - y0) * scale))
            draw.line([(margin_l, gy), (margin_l + cw * scale, gy)], fill=(0, 140, 220, 45), width=1)

    # Major grid lines + exact coordinate labels
    u_start = int(math.ceil(x0 / major_step_px) * major_step_px)
    for u in range(u_start, x1 + 1, major_step_px):
        gx = margin_l + int(round((u - x0) * scale))
        draw.line([(gx, margin_t - 6), (gx, margin_t + ch * scale)], fill=(0, 110, 200, 130), width=1)
        draw.text((gx - 12, margin_t - 22), str(u), fill=(0, 70, 150), font=font)

    v_start = int(math.ceil(y0 / major_step_px) * major_step_px)
    for v in range(v_start, y1 + 1, major_step_px):
        gy = margin_t + int(round((v - y0) * scale))
        draw.line([(margin_l - 6, gy), (margin_l + cw * scale, gy)], fill=(0, 110, 200, 130), width=1)
        draw.text((6, gy - 7), str(v), fill=(0, 70, 150), font=font)

    draw.rectangle([margin_l, margin_t, margin_l + cw * scale, margin_t + ch * scale], outline=(40, 40, 40), width=1)

    if overlay_points:
        r, g, b = point_color
        for name, (u, v) in overlay_points.items():
            if x0 <= u <= x1 and y0 <= v <= y1:
                px = margin_l + (u - x0) * scale
                py = margin_t + (v - y0) * scale
                draw.line([(px - 7, py), (px + 7, py)], fill=(r, g, b, 255), width=2)
                draw.line([(px, py - 7), (px, py + 7)], fill=(r, g, b, 255), width=2)
                draw.ellipse([px - 3, py - 3, px + 3, py + 3], outline=(255, 255, 255, 255), width=1)
                draw.text((px + 6, py - 12), name, fill=(r, g, b, 255), font=font)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
    return {
        "out_path": str(out_path),
        "orig_size": [w_orig, h_orig],
        "crop_box": [x0, y0, x1, y1],
        "upscale": scale,
        "major_step_px": major_step_px,
        "minor_step_px": minor_step_px,
    }


def make_side_by_side_grid_board(
    left_img: Path | np.ndarray,
    right_img: Path | np.ndarray,
    out_path: Path,
    *,
    crop_box: tuple[int, int, int, int],
    left_title: str = "Reference",
    right_title: str = "Candidate",
    upscale: int = 3,
    major_step_px: int = 20,
    minor_step_px: int = 5,
    left_points: dict[str, tuple[float, float]] | None = None,
    right_points: dict[str, tuple[float, float]] | None = None,
) -> Path:
    """Create a side-by-side calibrated grid comparison board (same crop_box on both)."""
    tmp_l = out_path.with_name(out_path.stem + "_tmpL.png")
    tmp_r = out_path.with_name(out_path.stem + "_tmpR.png")
    make_grid_crop(
        left_img, tmp_l, crop_box=crop_box, upscale=upscale,
        major_step_px=major_step_px, minor_step_px=minor_step_px,
        title=left_title, overlay_points=left_points, point_color=(20, 175, 50),
    )
    make_grid_crop(
        right_img, tmp_r, crop_box=crop_box, upscale=upscale,
        major_step_px=major_step_px, minor_step_px=minor_step_px,
        title=right_title, overlay_points=right_points, point_color=(220, 25, 160),
    )
    im_l = Image.open(tmp_l)
    im_r = Image.open(tmp_r)
    board = Image.new("RGB", (im_l.width + im_r.width + 12, max(im_l.height, im_r.height)), (235, 235, 235))
    board.paste(im_l, (0, 0))
    board.paste(im_r, (im_l.width + 12, 0))
    board.save(out_path)
    im_l.close()
    im_r.close()
    tmp_l.unlink(missing_ok=True)
    tmp_r.unlink(missing_ok=True)
    return out_path


def camera_ray_world(camera: PinholeCamera, u: float, v: float) -> tuple[np.ndarray, np.ndarray]:
    """Return unit ray (origin_world, dir_world) for pixel center (u, v) in Blender/NeRF convention."""
    xn = (float(u) - camera.cx) / camera.fx
    yn = -(float(v) - camera.cy) / camera.fy
    d_cam = np.array([xn, yn, -1.0], dtype=np.float64)
    d_cam /= float(np.linalg.norm(d_cam))
    c2w = camera.camera_to_world
    origin = c2w[:3, 3].astype(np.float64)
    direction = c2w[:3, :3] @ d_cam
    direction /= float(np.linalg.norm(direction))
    return origin, direction


def triangulate_point_rays(
    observations: list[tuple[PinholeCamera, tuple[float, float]]],
) -> dict[str, Any]:
    """Least-squares 3D ray-intersection triangulation with per-view pixel reprojection check.

    Self-verifying: returns exact reprojection error in pixels for every observing camera
    so outlier VLM picks are automatically detected and flagged.
    """
    if len(observations) < 2:
        raise ValueError("Triangulation requires at least 2 camera observations.")
    a_mat = np.zeros((3, 3), dtype=np.float64)
    b_vec = np.zeros(3, dtype=np.float64)
    rays = []
    for cam, (u, v) in observations:
        o, d = camera_ray_world(cam, u, v)
        rays.append((cam, (float(u), float(v)), o, d))
        proj = np.eye(3) - np.outer(d, d)
        a_mat += proj
        b_vec += proj @ o
    xyz = np.linalg.solve(a_mat, b_vec)

    per_view_err: dict[str, float] = {}
    ray_dists: list[float] = []
    for cam, (u, v), o, d in rays:
        uv_proj, _, _ = project_points(xyz[None, :], cam)
        err_px = float(np.hypot(uv_proj[0, 0] - u, uv_proj[0, 1] - v))
        per_view_err[cam.id] = round(err_px, 3)
        ray_dists.append(float(np.linalg.norm((xyz - o) - np.dot(xyz - o, d) * d)))

    max_err_px = max(per_view_err.values())
    return {
        "xyz_mm": [round(float(c), 4) for c in xyz],
        "reproj_err_px": per_view_err,
        "max_reproj_err_px": round(max_err_px, 3),
        "rms_ray_dist_mm": round(float(math.sqrt(np.mean(np.square(ray_dists)))), 4),
        "n_views": len(observations),
    }


def triangulate_landmark_set(
    cameras_by_id: dict[str, PinholeCamera],
    landmarks_2d_by_name: dict[str, dict[str, list[float] | tuple[float, float]]],
    *,
    reproj_warn_px: float = 4.0,
) -> dict[str, Any]:
    """Triangulate a dictionary {landmark_name: {cam_id: [u, v], ...}} into metric 3D."""
    out: dict[str, Any] = {}
    warnings: list[dict[str, Any]] = []
    for name, obs_map in landmarks_2d_by_name.items():
        obs = [(cameras_by_id[cid], (float(uv[0]), float(uv[1]))) for cid, uv in obs_map.items() if cid in cameras_by_id]
        if len(obs) < 2:
            out[name] = {"error": "fewer_than_2_views", "n_views": len(obs)}
            continue
        res = triangulate_point_rays(obs)
        out[name] = res
        if res["max_reproj_err_px"] > reproj_warn_px:
            warnings.append({"landmark": name, "max_reproj_err_px": res["max_reproj_err_px"], "per_view": res["reproj_err_px"]})
    return {"landmarks_3d": out, "warnings": warnings}


def raycast_uv_to_mesh(
    mesh: trimesh.Trimesh,
    camera: PinholeCamera,
    uv_points: dict[str, tuple[float, float]],
    *,
    render: RenderResult | None = None,
    search_radius_px: int = 3,
) -> dict[str, dict[str, Any]]:
    """Back-project 2D pixel coordinates (u, v) onto a mesh's exact pinhole depth buffer -> 3D mm."""
    r = render if render is not None else render_pinhole(mesh, camera)
    h, w = camera.height, camera.width
    c2w = camera.camera_to_world
    results: dict[str, dict[str, Any]] = {}
    for name, (u, v) in uv_points.items():
        px = int(round(u))
        py = int(round(v))
        depth_val = None
        if 0 <= px < w and 0 <= py < h and math.isfinite(float(r.depth[py, px])):
            depth_val = float(r.depth[py, px])
            hit_u, hit_v = float(u), float(v)
        else:
            # Search small neighborhood for nearest valid foreground pixel (edge landmarks).
            x0, x1 = max(0, px - search_radius_px), min(w, px + search_radius_px + 1)
            y0, y1 = max(0, py - search_radius_px), min(h, py + search_radius_px + 1)
            patch = r.depth[y0:y1, x0:x1]
            ys, xs = np.where(np.isfinite(patch))
            if len(xs) > 0:
                dists = (xs + x0 - u) ** 2 + (ys + y0 - v) ** 2
                bi = int(np.argmin(dists))
                depth_val = float(patch[ys[bi], xs[bi]])
                hit_u, hit_v = float(xs[bi] + x0), float(ys[bi] + y0)
        if depth_val is None:
            results[name] = {"hit": False, "uv": [float(u), float(v)]}
            continue
        xn = (hit_u - camera.cx) / camera.fx
        yn = -(hit_v - camera.cy) / camera.fy
        p_cam = np.array([xn * depth_val, yn * depth_val, -depth_val], dtype=np.float64)
        p_world = c2w[:3, :3] @ p_cam + c2w[:3, 3]
        results[name] = {
            "hit": True,
            "uv": [round(float(u), 2), round(float(v), 2)],
            "depth_mm": round(depth_val, 4),
            "xyz_mm": [round(float(c), 4) for c in p_world],
        }
    return results


def compute_facial_ratios(lm_2d: dict[str, list[float] | tuple[float, float]]) -> dict[str, float | None]:
    """Compute scale-invariant facial identity ratios from front-view 2D landmarks.

    Expected keys (all optional; missing keys yield None):
      eye_l, eye_r, nose_tip, mouth_center, mouth_l, mouth_r, chin, brow_l, brow_r, hairline_part
    """
    def _pt(k: str) -> np.ndarray | None:
        v = lm_2d.get(k)
        return np.asarray(v, dtype=np.float64) if v is not None else None

    el, er = _pt("eye_l"), _pt("eye_r")
    nose, mouth, chin = _pt("nose_tip"), _pt("mouth_center"), _pt("chin")
    ml, mr = _pt("mouth_l"), _pt("mouth_r")
    eye_mid = 0.5 * (el + er) if (el is not None and er is not None) else None
    face_h = float(chin[1] - eye_mid[1]) if (chin is not None and eye_mid is not None) else None
    inter_eye = float(np.linalg.norm(er - el)) if (el is not None and er is not None) else None

    def _safe_div(num: float | None, den: float | None) -> float | None:
        if num is None or den is None or abs(den) < 1e-6:
            return None
        return round(float(num / den), 4)

    return {
        "face_eye_to_chin_px": round(face_h, 2) if face_h is not None else None,
        "inter_eye_px": round(inter_eye, 2) if inter_eye is not None else None,
        "ratio_eye_nose_over_eye_chin": _safe_div(float(nose[1] - eye_mid[1]) if (nose is not None and eye_mid is not None) else None, face_h),
        "ratio_eye_mouth_over_eye_chin": _safe_div(float(mouth[1] - eye_mid[1]) if (mouth is not None and eye_mid is not None) else None, face_h),
        "ratio_nose_mouth_over_eye_chin": _safe_div(float(mouth[1] - nose[1]) if (mouth is not None and nose is not None) else None, face_h),
        "ratio_inter_eye_over_eye_chin": _safe_div(inter_eye, face_h),
        "ratio_mouth_width_over_inter_eye": _safe_div(float(np.linalg.norm(mr - ml)) if (ml is not None and mr is not None) else None, inter_eye),
    }


def save_json(data: Any, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return path
