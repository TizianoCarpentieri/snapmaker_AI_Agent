"""P1 camera-aware geometric layer (1:1 compatible with eval3d.py and Pixal3D MV).

Handles:
- Distortion rectification (Brown-Conrady) without external OpenCV dependency
- Symmetric square padding with exact intrinsic/FoV recalculation (no 4:3 stretch)
- Canonical front-view rig normalization with inverse world_up_transform
- Turnaround rigs (3/4/N orthogonal/orbital views) & base-ellipse elevation estimation
- 1:1 manifest I/O between eval3d.py (P0) and Pixal3D MV transforms.json (P1)
- Configurable external cache/venv location (U1_AI3D_CACHE_DIR, e.g. D:\\u1_ai3d_cache)
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from scipy.ndimage import map_coordinates

from u1tools.eval3d import CAMERA_CONVENTION, SCHEMA_VERSION, PinholeCamera, make_look_at_camera


def ai3d_mv_cache_root(root: Path) -> Path:
    """Return the configured directory for heavy P1 GPU caches/weights/runtime.

    Checks U1_AI3D_CACHE_DIR (or .env); defaults to D:\\u1_ai3d_cache on Windows for the active
    repository when that directory exists, otherwise <root>/.venv-ai3d-mv (keeping tmp_path tests isolated).
    """
    from u1tools.paths import repo_root

    env_dir = os.getenv("U1_AI3D_CACHE_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    if os.name == "nt" and root.resolve() == repo_root().resolve():
        default_d = Path(r"D:\u1_ai3d_cache")
        if default_d.exists():
            return default_d
    return (root / ".venv-ai3d-mv").resolve()


def ai3d_mv_venv_dir(root: Path) -> Path:
    """Isolated Python 3.12 venv directory for PyTorch P1 runtime (Pixal3D MV + MapAnything)."""
    override = os.getenv("U1_AI3D_MV_VENV", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    cache = ai3d_mv_cache_root(root)
    if cache.name == ".venv-ai3d-mv":
        return cache
    return cache / "venv-ai3d-mv"


def ai3d_mv_hf_home(root: Path) -> Path:
    override = os.getenv("U1_AI3D_HF_HOME", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return ai3d_mv_cache_root(root) / "hf_cache"


def _copy_camera(cam: PinholeCamera, **updates: Any) -> PinholeCamera:
    data = cam.to_dict()
    intr = dict(data["intrinsics"])
    for key in ("fx", "fy", "cx", "cy", "distortion"):
        if key in updates:
            intr[key] = updates.pop(key)
    data["intrinsics"] = intr
    for k, v in updates.items():
        data[k] = v.tolist() if isinstance(v, np.ndarray) else v
    return PinholeCamera.from_dict(data)


def undistort_image_and_camera(image: Image.Image, camera: PinholeCamera) -> tuple[Image.Image, PinholeCamera]:
    """Rectify radial/tangential Brown-Conrady distortion using bilinear resampling."""
    if not any(abs(c) > 1e-12 for c in camera.distortion):
        return image, camera

    k1, k2, p1, p2, k3 = camera.distortion
    arr = np.asarray(image.convert("RGBA"), dtype=np.float32)
    h, w = arr.shape[:2]
    us, vs = np.meshgrid(np.arange(w, dtype=np.float64) + 0.5, np.arange(h, dtype=np.float64) + 0.5)
    xn = (us - camera.cx) / camera.fx
    yn = -(vs - camera.cy) / camera.fy
    r2 = xn * xn + yn * yn
    rad = 1.0 + k1 * r2 + k2 * (r2 ** 2) + k3 * (r2 ** 3)
    xd = xn * rad + 2.0 * p1 * xn * yn + p2 * (r2 + 2.0 * xn * xn)
    yd = yn * rad + p1 * (r2 + 2.0 * yn * yn) + 2.0 * p2 * xn * yn
    src_u = camera.fx * xd + camera.cx - 0.5
    src_v = -camera.fy * yd + camera.cy - 0.5

    out = np.zeros_like(arr)
    for ch in range(4):
        out[:, :, ch] = map_coordinates(arr[:, :, ch], [src_v, src_u], order=1, mode="constant", cval=0.0)
    rect_img = Image.fromarray(np.clip(np.rint(out), 0, 255).astype(np.uint8), mode="RGBA")
    rect_cam = _copy_camera(camera, distortion=(0.0, 0.0, 0.0, 0.0, 0.0))
    return rect_img, rect_cam


def crop_image_and_camera(
    image: Image.Image,
    camera: PinholeCamera,
    crop_box: tuple[int, int, int, int],
) -> tuple[Image.Image, PinholeCamera]:
    """Crop an image to (x0, y0, x1, y1) and shift principal point (cx, cy) consistently."""
    x0, y0, x1, y1 = (int(v) for v in crop_box)
    if x0 < 0 or y0 < 0 or x1 <= x0 or y1 <= y0 or x1 > image.width or y1 > image.height:
        raise ValueError(f"Invalid crop_box {crop_box} for image {image.width}x{image.height}")
    cropped = image.crop((x0, y0, x1, y1))
    prev = camera.crop_box or (0, 0, camera.width, camera.height)
    new_box = (prev[0] + x0, prev[1] + y0, prev[0] + x1, prev[1] + y1)
    new_cam = _copy_camera(
        camera,
        width=x1 - x0,
        height=y1 - y0,
        cx=camera.cx - x0,
        cy=camera.cy - y0,
        crop_box=new_box,
    )
    return cropped, new_cam


def pad_to_square_camera(
    image: Image.Image,
    camera: PinholeCamera,
    *,
    fill: tuple[int, int, int, int] = (0, 0, 0, 0),
    rectify: bool = True,
) -> tuple[Image.Image, PinholeCamera, tuple[int, int, int, int]]:
    """Pad a rectangular view to a square canvas without aspect distortion and update intrinsics.

    Example: 1200x1600 -> +200 px left/right -> 1600x1600, cx += 200, hfov_rad = 2*atan(1600/(2*fx)).
    Returns (square_rgba, updated_camera, pad_ltrb).
    """
    work_img, work_cam = undistort_image_and_camera(image, camera) if rectify else (image, camera)
    rgba = work_img.convert("RGBA")
    w, h = rgba.size
    if w != work_cam.width or h != work_cam.height:
        raise ValueError(f"Image size {w}x{h} disagrees with camera {work_cam.width}x{work_cam.height}")

    side = max(w, h)
    pad_left = (side - w) // 2
    pad_right = side - w - pad_left
    pad_top = (side - h) // 2
    pad_bottom = side - h - pad_top

    if pad_left == 0 and pad_right == 0 and pad_top == 0 and pad_bottom == 0:
        return rgba, work_cam, (0, 0, 0, 0)

    canvas = Image.new("RGBA", (side, side), fill)
    canvas.paste(rgba, (pad_left, pad_top))
    updated = _copy_camera(
        work_cam,
        width=side,
        height=side,
        cx=work_cam.cx + pad_left,
        cy=work_cam.cy + pad_top,
    )
    return canvas, updated, (pad_left, pad_top, pad_right, pad_bottom)


def canonical_front_matrix(distance: float) -> np.ndarray:
    """Blender/NeRF canonical front view c2w: eye=(0, -d, 0), +X right, +Y world-Z up, -Z forward."""
    return np.array([
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 0.0, -1.0, -float(distance)],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ], dtype=np.float64)


def normalize_rig_to_canonical_front(
    cameras: list[PinholeCamera],
    *,
    main_index: int = 0,
    subject_center: tuple[float, float, float] | np.ndarray = (0.0, 0.0, 0.0),
) -> tuple[list[PinholeCamera], np.ndarray, np.ndarray]:
    """Transform an entire camera rig so cameras[main_index] matches the canonical front view.

    Returns (normalized_cameras, world_to_canonical_4x4, world_up_transform_4x4), where
    world_up_transform == inv(world_to_canonical) maps generated meshes back to the physical world.
    """
    if not cameras or not 0 <= main_index < len(cameras):
        raise ValueError("Invalid main_index for camera rig normalization.")

    center = np.asarray(subject_center, dtype=np.float64).reshape(3)
    t_center = np.eye(4, dtype=np.float64)
    t_center[:3, 3] = -center

    c0_centered = t_center @ cameras[main_index].camera_to_world
    d0 = float(np.linalg.norm(c0_centered[:3, 3]))
    if d0 < 1e-6:
        raise ValueError("Main camera coincides with subject_center.")
    f0 = canonical_front_matrix(d0)

    # Map world -> centered -> canonical front frame.
    world_to_canon = f0 @ np.linalg.inv(c0_centered) @ t_center
    world_up_transform = np.linalg.inv(world_to_canon)

    normalized = [
        _copy_camera(cam, camera_to_world=(world_to_canon @ cam.camera_to_world))
        for cam in cameras
    ]
    return normalized, world_to_canon, world_up_transform


def make_turnaround_rig(
    azimuths_deg: list[float] | tuple[float, ...] = (0.0, 90.0, 180.0, 270.0),
    *,
    view_ids: list[str] | None = None,
    elevation_deg: float = 0.0,
    distance: float = 2.5,
    width: int = 1024,
    height: int = 1024,
    hfov_deg: float = 40.0,
    target: tuple[float, float, float] = (0.0, 0.0, 0.0),
    splits: list[str] | None = None,
    pose_source: str = "turnaround_fixed",
    focal_source: str = "assumed",
) -> list[PinholeCamera]:
    """Create a deterministic fixed-step turnaround rig (0=front -Y, 90=right +X, 180=back +Y, 270=left -X)."""
    n = len(azimuths_deg)
    if n == 0:
        raise ValueError("At least one azimuth angle is required.")
    default_names = {0: "front", 90: "right", 180: "back", 270: "left"}
    ids = view_ids or [default_names.get(int(round(a)) % 360, f"view_{i:02d}_az{int(round(a)):03d}")
                       for i, a in enumerate(azimuths_deg)]
    if len(ids) != n:
        raise ValueError("view_ids length must match azimuths_deg.")
    sp = splits or ["used"] * n
    if len(sp) != n:
        raise ValueError("splits length must match azimuths_deg.")

    tgt = np.asarray(target, dtype=np.float64)
    el = math.radians(elevation_deg)
    r_xy = distance * math.cos(el)
    z = distance * math.sin(el)

    cams: list[PinholeCamera] = []
    for cid, az_deg, split in zip(ids, azimuths_deg, sp):
        az = math.radians(az_deg)
        # az=0 -> (0, -r_xy, z); az=90 -> (+r_xy, 0, z); az=180 -> (0, +r_xy, z); az=270 -> (-r_xy, 0, z)
        eye = tgt + np.array([r_xy * math.sin(az), -r_xy * math.cos(az), z], dtype=np.float64)
        cams.append(make_look_at_camera(
            cid, eye, tgt, width=width, height=height, hfov_deg=hfov_deg,
            split=split, pose_source=pose_source, focal_source=focal_source,
        ))
    return cams


def estimate_elevation_from_base_ellipse(points_xy: np.ndarray) -> dict[str, float]:
    """Estimate camera elevation angle from a circular pedestal rim projected as a 2D ellipse.

    Uses algebraic conic fitting (a x^2 + b xy + c y^2 + d x + e y + f = 0) via SVD on centered points.
    For a horizontal circle viewed under mild perspective, sin(elevation) ≈ minor_axis / major_axis.
    """
    pts = np.asarray(points_xy, dtype=np.float64).reshape(-1, 2)
    if len(pts) < 6:
        raise ValueError("At least 6 rim points are required to fit a base ellipse.")
    mean = pts.mean(axis=0)
    scale = max(float(np.std(pts)), 1e-6)
    p = (pts - mean) / scale
    x, y = p[:, 0], p[:, 1]
    design = np.column_stack([x * x, x * y, y * y, x, y, np.ones_like(x)])
    _, _, vh = np.linalg.svd(design)
    a, b, c, d, e, f = vh[-1]
    # Center of conic in normalized coordinates.
    q = np.array([[a, b / 2.0], [b / 2.0, c]], dtype=np.float64)
    det_q = float(np.linalg.det(q))
    if det_q <= 1e-12:
        raise ValueError("Points do not form a valid ellipse.")
    rhs = np.array([-d / 2.0, -e / 2.0], dtype=np.float64)
    c_norm = np.linalg.solve(q, rhs)
    f_cent = float(c_norm @ q @ c_norm + d * c_norm[0] + e * c_norm[1] + f)
    evals, evecs = np.linalg.eigh(q)
    # Semi-axes squared = -f_cent / evals (flip sign if needed).
    axes_sq = -f_cent / evals
    if np.any(axes_sq <= 0):
        axes_sq = f_cent / evals
    if np.any(axes_sq <= 0):
        raise ValueError("Degenerate ellipse fit.")
    semi = np.sqrt(axes_sq) * scale
    major = float(np.max(semi))
    minor = float(np.min(semi))
    ratio = float(np.clip(minor / max(major, 1e-9), 0.0, 1.0))
    el_deg = math.degrees(math.asin(ratio))
    major_vec = evecs[:, int(np.argmin(np.abs(evals)))]
    roll_deg = math.degrees(math.atan2(float(major_vec[1]), float(major_vec[0])))
    center_xy = c_norm * scale + mean
    return {
        "center_x": round(float(center_xy[0]), 3),
        "center_y": round(float(center_xy[1]), 3),
        "semi_major_px": round(major, 3),
        "semi_minor_px": round(minor, 3),
        "axis_ratio": round(ratio, 5),
        "elevation_deg": round(el_deg, 2),
        "roll_deg": round(roll_deg, 2),
    }


def save_eval3d_manifest(
    path: Path,
    cameras: list[PinholeCamera],
    *,
    case_id: str = "custom",
    visibility_scope: str = "private",
    world_up_transform: np.ndarray | None = None,
    regions: dict[str, Any] | None = None,
    landmarks_3d: list[dict[str, Any]] | None = None,
    curves_3d: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Write a P0/P1 unified camera manifest JSON directly consumable by eval3d.py."""
    wup = np.eye(4, dtype=np.float64) if world_up_transform is None else np.asarray(world_up_transform, dtype=np.float64)
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "visibility_scope": visibility_scope,
        "camera_convention": CAMERA_CONVENTION,
        "world_up_transform": wup.tolist(),
        "views": [c.to_dict() for c in cameras],
    }
    if regions is not None:
        payload["regions"] = regions
    if landmarks_3d is not None:
        payload["landmarks_3d"] = landmarks_3d
    if curves_3d is not None:
        payload["curves_3d"] = curves_3d
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def load_eval3d_manifest(path: Path) -> tuple[list[PinholeCamera], dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    cameras = [PinholeCamera.from_dict(v) for v in data["views"]]
    return cameras, data


def export_pixal3d_transforms(
    cameras: list[PinholeCamera],
    image_rel_paths: list[str],
    out_path: Path,
    *,
    mesh_scale: float = 1.0,
    world_up_transform: np.ndarray | None = None,
    confidence_mask_rel_paths: list[str | None] | None = None,
) -> dict[str, Any]:
    """Export normalized square cameras into TencentARC/Pixal3D inference_mv.py transforms.json format."""
    if len(cameras) != len(image_rel_paths):
        raise ValueError("cameras and image_rel_paths must have identical lengths.")
    frames = []
    for idx, (cam, rel) in enumerate(zip(cameras, image_rel_paths)):
        if cam.width != cam.height:
            raise ValueError(f"Pixal3D MV requires square padded views; view '{cam.id}' is {cam.width}x{cam.height}.")
        fr: dict[str, Any] = {
            "name": cam.id,
            "file_path": rel,
            "camera_angle_x": cam.hfov_rad,
            "transform_matrix": np.asarray(cam.camera_to_world, dtype=np.float64).tolist(),
            "pose_source": cam.pose_source,
            "focal_source": cam.focal_source,
        }
        if confidence_mask_rel_paths and confidence_mask_rel_paths[idx]:
            fr["confidence_mask_path"] = confidence_mask_rel_paths[idx]
        frames.append(fr)

    wup = np.eye(4, dtype=np.float64) if world_up_transform is None else np.asarray(world_up_transform, dtype=np.float64)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "camera_convention": CAMERA_CONVENTION,
        "camera_angle_x": cameras[0].hfov_rad,
        "mesh_scale": float(mesh_scale),
        "world_up_transform": wup.tolist(),
        "frames": frames,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload
