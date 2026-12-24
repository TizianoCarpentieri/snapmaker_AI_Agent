"""P0 objective 2D/3D visual and geometric evaluator (CPU pinhole 1/z, uniform surface metrics).

Camera convention matches Blender/NeRF (+X right, +Y up, -Z forward) so manifests are directly
reusable in P1 camera calibration and native multiview integration.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import binary_erosion, distance_transform_edt
from scipy.spatial import cKDTree
import trimesh

from u1tools.iojson import emit
from u1tools.mesh import load_mesh
from u1tools.paths import load_dotenv, repo_root

SCHEMA_VERSION = "1.0"
CAMERA_CONVENTION = "blender_nerf"


@dataclass
class PinholeCamera:
    """Calibrated pinhole camera in Blender/NeRF camera-to-world convention."""

    id: str
    width: int
    height: int
    fx: float
    fy: float
    cx: float
    cy: float
    camera_to_world: np.ndarray  # (4, 4) float64
    split: str = "used"  # "used" | "holdout"
    crop_box: tuple[int, int, int, int] | None = None
    distortion: tuple[float, float, float, float, float] = (0.0, 0.0, 0.0, 0.0, 0.0)
    pose_source: str = "synthetic_gt"
    focal_source: str = "synthetic_gt"
    near: float = 0.5
    far: float = 1e5
    image_path: str | None = None
    mask_path: str | None = None
    subject_height_px: float | None = None
    face_height_px: float | None = None
    landmarks_2d: list[dict[str, Any]] = field(default_factory=list)
    curves_2d: list[dict[str, Any]] = field(default_factory=list)
    occlusions: list[dict[str, Any]] = field(default_factory=list)

    @property
    def hfov_rad(self) -> float:
        return float(2.0 * math.atan(self.width / (2.0 * self.fx)))

    @property
    def world_to_camera(self) -> np.ndarray:
        return np.linalg.inv(self.camera_to_world)

    def to_dict(self) -> dict[str, Any]:
        crop = list(self.crop_box) if self.crop_box is not None else [0, 0, self.width, self.height]
        return {
            "id": self.id,
            "split": self.split,
            "width": int(self.width),
            "height": int(self.height),
            "crop_box": crop,
            "intrinsics": {
                "fx": float(self.fx),
                "fy": float(self.fy),
                "cx": float(self.cx),
                "cy": float(self.cy),
                "hfov_rad": self.hfov_rad,
                "distortion": [float(x) for x in self.distortion],
            },
            "camera_to_world": np.asarray(self.camera_to_world, dtype=np.float64).tolist(),
            "pose_source": self.pose_source,
            "focal_source": self.focal_source,
            "near": float(self.near),
            "far": float(self.far),
            "image_path": self.image_path,
            "mask_path": self.mask_path,
            "subject_height_px": self.subject_height_px,
            "face_height_px": self.face_height_px,
            "landmarks_2d": self.landmarks_2d,
            "curves_2d": self.curves_2d,
            "occlusions": self.occlusions,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PinholeCamera":
        intr = data["intrinsics"]
        c2w = np.asarray(data["camera_to_world"], dtype=np.float64)
        if c2w.shape != (4, 4):
            raise ValueError(f"camera_to_world must be 4x4, got {c2w.shape}")
        crop = tuple(int(v) for v in data["crop_box"]) if data.get("crop_box") is not None else None
        dist = tuple(float(v) for v in intr.get("distortion", (0.0, 0.0, 0.0, 0.0, 0.0)))
        return cls(
            id=str(data["id"]),
            width=int(data["width"]),
            height=int(data["height"]),
            fx=float(intr["fx"]),
            fy=float(intr["fy"]),
            cx=float(intr["cx"]),
            cy=float(intr["cy"]),
            camera_to_world=c2w,
            split=str(data.get("split", "used")),
            crop_box=crop,
            distortion=dist,  # type: ignore[arg-type]
            pose_source=str(data.get("pose_source", "estimated")),
            focal_source=str(data.get("focal_source", "estimated")),
            near=float(data.get("near", 0.5)),
            far=float(data.get("far", 1e5)),
            image_path=data.get("image_path"),
            mask_path=data.get("mask_path"),
            subject_height_px=data.get("subject_height_px"),
            face_height_px=data.get("face_height_px"),
            landmarks_2d=list(data.get("landmarks_2d") or []),
            curves_2d=list(data.get("curves_2d") or []),
            occlusions=list(data.get("occlusions") or []),
        )


def make_look_at_camera(
    cam_id: str,
    eye: tuple[float, float, float] | np.ndarray,
    target: tuple[float, float, float] | np.ndarray,
    *,
    width: int = 320,
    height: int = 320,
    hfov_deg: float = 45.0,
    up: tuple[float, float, float] = (0.0, 0.0, 1.0),
    split: str = "used",
    pose_source: str = "synthetic_gt",
    focal_source: str = "synthetic_gt",
    near: float = 0.5,
) -> PinholeCamera:
    """Build a right-handed Blender/NeRF camera-to-world matrix (+X right, +Y up, -Z forward)."""
    eye_v = np.asarray(eye, dtype=np.float64)
    tgt_v = np.asarray(target, dtype=np.float64)
    up_v = np.asarray(up, dtype=np.float64)
    forward = tgt_v - eye_v
    norm_f = float(np.linalg.norm(forward))
    if norm_f < 1e-9:
        raise ValueError("Camera eye and target coincide.")
    forward /= norm_f
    # Handle poles where forward is parallel to world up.
    if abs(float(np.dot(forward, up_v / np.linalg.norm(up_v)))) > 0.999:
        up_v = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    right = np.cross(forward, up_v)
    right /= np.linalg.norm(right)
    cam_up = np.cross(right, forward)
    cam_up /= np.linalg.norm(cam_up)
    z_axis = -forward  # Blender/NeRF looks along -Z.

    c2w = np.eye(4, dtype=np.float64)
    c2w[:3, 0] = right
    c2w[:3, 1] = cam_up
    c2w[:3, 2] = z_axis
    c2w[:3, 3] = eye_v

    hfov_rad = math.radians(hfov_deg)
    fx = width / (2.0 * math.tan(hfov_rad / 2.0))
    return PinholeCamera(
        id=cam_id,
        width=width,
        height=height,
        fx=fx,
        fy=fx,
        cx=width / 2.0,
        cy=height / 2.0,
        camera_to_world=c2w,
        split=split,
        crop_box=(0, 0, width, height),
        pose_source=pose_source,
        focal_source=focal_source,
        near=near,
    )


def project_points(
    points_world: np.ndarray,
    camera: PinholeCamera,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Project 3D world points into image pixels (u, v) and positive optical depth d = -z_cam."""
    pts = np.asarray(points_world, dtype=np.float64).reshape(-1, 3)
    w2c = camera.world_to_camera
    pts_c = pts @ w2c[:3, :3].T + w2c[:3, 3]
    depth = -pts_c[:, 2]
    in_front = depth >= camera.near
    safe_d = np.where(in_front, depth, 1.0)
    xn = pts_c[:, 0] / safe_d
    yn = pts_c[:, 1] / safe_d
    if any(abs(c) > 1e-12 for c in camera.distortion):
        k1, k2, p1, p2, k3 = camera.distortion
        r2 = xn * xn + yn * yn
        radial = 1.0 + k1 * r2 + k2 * r2 * r2 + k3 * r2 * r2 * r2
        xd = xn * radial + 2.0 * p1 * xn * yn + p2 * (r2 + 2.0 * xn * xn)
        yd = yn * radial + p1 * (r2 + 2.0 * yn * yn) + 2.0 * p2 * xn * yn
    else:
        xd, yd = xn, yn
    u = camera.fx * xd + camera.cx
    v = -camera.fy * yd + camera.cy
    uv = np.column_stack([u, v])
    return uv, depth, in_front


def _clip_triangles_near(
    tris_c: np.ndarray,
    face_ids: np.ndarray,
    near: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Exact Sutherland-Hodgman triangle clipping against optical depth d = -z_cam >= near."""
    depths = -tris_c[:, :, 2]  # (N, 3)
    inside = depths >= near
    n_in = inside.sum(axis=1)

    keep_all = n_in == 3
    out_tris: list[np.ndarray] = []
    out_fids: list[np.ndarray] = []
    if np.any(keep_all):
        out_tris.append(tris_c[keep_all])
        out_fids.append(face_ids[keep_all])

    # 1 vertex inside -> 1 clipped triangle preserving winding.
    one_mask = n_in == 1
    if np.any(one_mask):
        t1 = tris_c[one_mask]
        d1 = depths[one_mask]
        in1 = inside[one_mask]
        f1 = face_ids[one_mask]
        # Cyclically rotate so index 0 is the single inside vertex.
        idx0 = np.argmax(in1, axis=1)
        rows = np.arange(len(t1))
        a, b, c = t1[rows, idx0], t1[rows, (idx0 + 1) % 3], t1[rows, (idx0 + 2) % 3]
        da, db, dc = d1[rows, idx0], d1[rows, (idx0 + 1) % 3], d1[rows, (idx0 + 2) % 3]
        tab = ((da - near) / np.maximum(da - db, 1e-12))[:, None]
        tac = ((da - near) / np.maximum(da - dc, 1e-12))[:, None]
        p_ab = a + tab * (b - a)
        p_ac = a + tac * (c - a)
        out_tris.append(np.stack([a, p_ab, p_ac], axis=1))
        out_fids.append(f1)

    # 2 vertices inside -> 2 clipped triangles preserving winding.
    two_mask = n_in == 2
    if np.any(two_mask):
        t2 = tris_c[two_mask]
        d2 = depths[two_mask]
        in2 = inside[two_mask]
        f2 = face_ids[two_mask]
        # Cyclically rotate so index 2 is the single outside vertex.
        out_idx = np.argmin(in2, axis=1)
        rows = np.arange(len(t2))
        a, b, c = t2[rows, (out_idx + 1) % 3], t2[rows, (out_idx + 2) % 3], t2[rows, out_idx]
        da, db, dc = d2[rows, (out_idx + 1) % 3], d2[rows, (out_idx + 2) % 3], d2[rows, out_idx]
        tac = ((da - near) / np.maximum(da - dc, 1e-12))[:, None]
        tbc = ((db - near) / np.maximum(db - dc, 1e-12))[:, None]
        p_ac = a + tac * (c - a)
        p_bc = b + tbc * (c - b)
        out_tris.append(np.stack([a, b, p_bc], axis=1))
        out_tris.append(np.stack([a, p_bc, p_ac], axis=1))
        out_fids.append(f2)
        out_fids.append(f2)

    if not out_tris:
        return np.empty((0, 3, 3), dtype=np.float64), np.empty((0,), dtype=np.int64)
    return np.concatenate(out_tris, axis=0), np.concatenate(out_fids, axis=0)


@dataclass
class RenderResult:
    mask: np.ndarray        # (H, W) bool
    depth: np.ndarray       # (H, W) float32, +inf on background
    face_id: np.ndarray     # (H, W) int32, -1 on background
    rgb: np.ndarray         # (H, W, 3) uint8


def render_pinhole(
    mesh: trimesh.Trimesh,
    camera: PinholeCamera,
    *,
    base_color: tuple[int, int, int] = (145, 180, 195),
    cull_backface: bool | None = None,
    max_pixel_samples: int = 250_000_000,
) -> RenderResult:
    """Perspective CPU pinhole rasterizer with near-plane clipping and exact 1/z interpolation."""
    h, w = camera.height, camera.width
    w2c = camera.world_to_camera
    rot = w2c[:3, :3]
    verts_c = np.asarray(mesh.vertices, dtype=np.float64) @ rot.T + w2c[:3, 3]
    faces = np.asarray(mesh.faces, dtype=np.int64)
    face_normals_c = np.asarray(mesh.face_normals, dtype=np.float64) @ rot.T
    face_ids = np.arange(len(faces), dtype=np.int64)

    tris_c = verts_c[faces]
    # Exact perspective backface culling (valid on closed, positively wound solids).
    if cull_backface is None:
        cull_backface = bool(mesh.is_watertight and mesh.is_winding_consistent and mesh.volume > 0)
    if cull_backface:
        # In camera space, camera is at origin; front-facing iff dot(n_c, -v0_c) > 0 => dot(n_c, v0_c) < 0.
        front_mask = np.einsum("ij,ij->i", face_normals_c, tris_c[:, 0, :]) < 1e-9
        tris_c = tris_c[front_mask]
        face_ids = face_ids[front_mask]

    tris_c, face_ids = _clip_triangles_near(tris_c, face_ids, camera.near)
    if len(tris_c) == 0:
        return RenderResult(
            mask=np.zeros((h, w), dtype=bool),
            depth=np.full((h, w), np.inf, dtype=np.float32),
            face_id=np.full((h, w), -1, dtype=np.int32),
            rgb=np.full((h, w, 3), 245, dtype=np.uint8),
        )

    # Project clipped vertices; screen-space affine interpolation of 1/d is perspective-exact.
    d = -tris_c[:, :, 2]  # (M, 3), strictly >= near
    inv_d = 1.0 / d
    u = camera.fx * (tris_c[:, :, 0] * inv_d) + camera.cx
    v = -camera.fy * (tris_c[:, :, 1] * inv_d) + camera.cy
    if any(abs(c) > 1e-12 for c in camera.distortion):
        # Optional distortion applied consistently with project_points.
        k1, k2, p1, p2, k3 = camera.distortion
        xn = tris_c[:, :, 0] * inv_d
        yn = tris_c[:, :, 1] * inv_d
        r2 = xn * xn + yn * yn
        rad = 1.0 + k1 * r2 + k2 * r2 * r2 + k3 * r2 * r2 * r2
        xd = xn * rad + 2.0 * p1 * xn * yn + p2 * (r2 + 2.0 * xn * xn)
        yd = yn * rad + p1 * (r2 + 2.0 * yn * yn) + 2.0 * p2 * xn * yn
        u = camera.fx * xd + camera.cx
        v = -camera.fy * yd + camera.cy

    # Screen bounding box clipped to viewport pixel centers (px + 0.5, py + 0.5).
    x0 = np.maximum(0, np.ceil(u.min(axis=1) - 0.5).astype(np.int64))
    x1 = np.minimum(w - 1, np.floor(u.max(axis=1) - 0.5).astype(np.int64))
    y0 = np.maximum(0, np.ceil(v.min(axis=1) - 0.5).astype(np.int64))
    y1 = np.minimum(h - 1, np.floor(v.max(axis=1) - 0.5).astype(np.int64))

    det = (u[:, 1] - u[:, 0]) * (v[:, 2] - v[:, 0]) - (v[:, 1] - v[:, 0]) * (u[:, 2] - u[:, 0])
    valid = (x1 >= x0) & (y1 >= y0) & (np.abs(det) > 1e-10) & (d.min(axis=1) <= camera.far)
    u, v, inv_d = u[valid], v[valid], inv_d[valid]
    x0, x1, y0, y1, det = x0[valid], x1[valid], y0[valid], y1[valid], det[valid]
    face_ids = face_ids[valid]

    zbuf = np.zeros((h, w), dtype=np.uint64)
    if len(face_ids) > 0:
        widths = x1 - x0 + 1
        heights = y1 - y0 + 1
        counts = widths * heights
        total = int(counts.sum())
        if total > max_pixel_samples:
            raise ValueError(f"Projected triangle coverage ({total}) exceeds rasterizer budget.")
        ends = np.cumsum(counts)
        a_u, a_v = u[:, 0], v[:, 0]
        b_u, b_v = u[:, 1] - a_u, v[:, 1] - a_v
        c_u, c_v = u[:, 2] - a_u, v[:, 2] - a_v
        id0, id1, id2 = inv_d[:, 0], inv_d[:, 1], inv_d[:, 2]
        inv_det = 1.0 / det

        chunk = 200_000
        for start in range(0, total, chunk):
            idx = np.arange(start, min(start + chunk, total), dtype=np.int64)
            tri = np.searchsorted(ends, idx, side="right")
            off = idx + counts[tri] - ends[tri]
            px = x0[tri] + off % widths[tri]
            py = y0[tri] + off // widths[tri]
            dx = (px + 0.5) - a_u[tri]
            dy = (py + 0.5) - a_v[tri]
            w1 = (dx * c_v[tri] - dy * c_u[tri]) * inv_det[tri]
            w2 = (dy * b_u[tri] - dx * b_v[tri]) * inv_det[tri]
            w0 = 1.0 - w1 - w2
            hit = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
            if not np.any(hit):
                continue
            htri = tri[hit]
            # Perspective-exact 1/z interpolation; larger inv_d == closer to camera.
            inv_d_px = (w0[hit] * id0[htri] + w1[hit] * id1[htri] + w2[hit] * id2[htri]).astype(np.float32)
            # IEEE-754 positive float32 bit-pattern is strictly monotonic in value.
            key = (inv_d_px.view(np.uint32).astype(np.uint64) << 32) | (face_ids[htri].astype(np.uint64) + 1)
            np.maximum.at(zbuf, (py[hit], px[hit]), key)

    mask = zbuf > 0
    inv_d_out = (zbuf >> 32).astype(np.uint32).view(np.float32)
    depth_out = np.where(mask, 1.0 / np.maximum(inv_d_out, 1e-12), np.inf).astype(np.float32)
    fid_out = np.where(mask, (zbuf & 0xFFFFFFFF).astype(np.int64) - 1, -1).astype(np.int32)

    # Lambertian + gentle key-light shading using camera-space face normals.
    rgb = np.full((h, w, 3), 245, dtype=np.uint8)
    if np.any(mask):
        vis_fid = fid_out[mask]
        n_vis = face_normals_c[vis_fid].copy()
        n_vis[n_vis[:, 2] < 0] *= -1.0
        key = np.maximum(n_vis @ np.array([-0.42, 0.55, 0.72]), 0.0)
        light = 0.28 + 0.34 * np.maximum(n_vis[:, 2], 0.0) + 0.45 * key
        col = np.asarray(base_color, dtype=np.float64)[None, :]
        shaded = np.clip(light[:, None] * col + 14.0 * (key[:, None] ** 8), 0, 255).astype(np.uint8)
        rgb[mask] = shaded
    return RenderResult(mask=mask, depth=depth_out, face_id=fid_out, rgb=rgb)


def _silhouette_contour(mask: np.ndarray) -> np.ndarray:
    if not np.any(mask):
        return np.zeros_like(mask, dtype=bool)
    return mask & ~binary_erosion(mask, border_value=0)


def subject_height_from_mask(mask: np.ndarray) -> float:
    ys = np.where(np.any(mask, axis=1))[0]
    if len(ys) == 0:
        return 0.0
    return float(ys[-1] - ys[0] + 1)


def contour_metrics(
    mask_ref: np.ndarray,
    mask_cand: np.ndarray,
    *,
    subject_height_px: float | None = None,
) -> dict[str, Any]:
    """Symmetric pixel contour distances (median, p95, max) and IoU normalized by subject height."""
    c_ref = _silhouette_contour(mask_ref)
    c_cand = _silhouette_contour(mask_cand)
    union = int(np.sum(mask_ref | mask_cand))
    inter = int(np.sum(mask_ref & mask_cand))
    iou = float(inter / union) if union > 0 else 1.0
    subj_h = float(subject_height_px) if subject_height_px else subject_height_from_mask(mask_ref)

    if not np.any(c_ref) or not np.any(c_cand):
        return {
            "empty": True,
            "iou": round(iou, 6),
            "subject_height_px": round(subj_h, 3),
            "median_px": None,
            "p95_px": None,
            "max_px": None,
            "median_norm_subject": None,
            "p95_norm_subject": None,
            "max_norm_subject": None,
        }
    dt_cand = distance_transform_edt(~c_cand)
    dt_ref = distance_transform_edt(~c_ref)
    d_r2c = dt_cand[c_ref]
    d_c2r = dt_ref[c_cand]
    both = np.concatenate([d_r2c, d_c2r])
    med = float(np.median(both))
    p95 = float(np.percentile(both, 95))
    mx = float(np.max(both))
    denom = max(subj_h, 1.0)
    return {
        "empty": False,
        "iou": round(iou, 6),
        "subject_height_px": round(subj_h, 3),
        "median_px": round(med, 4),
        "p95_px": round(p95, 4),
        "max_px": round(mx, 4),
        "ref_to_cand_max_px": round(float(np.max(d_r2c)), 4),
        "cand_to_ref_max_px": round(float(np.max(d_c2r)), 4),
        "median_norm_subject": round(med / denom, 6),
        "p95_norm_subject": round(p95 / denom, 6),
        "max_norm_subject": round(mx / denom, 6),
    }


def check_points_visibility(
    points_world: np.ndarray,
    camera: PinholeCamera,
    render: RenderResult,
    *,
    tol_mm: float | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return (uv, visible_on_surface, occluded, missing_surface) for 3D points against depth buffer."""
    uv, depth, in_front = project_points(points_world, camera)
    h, w = camera.height, camera.width
    px = np.floor(uv[:, 0]).astype(np.int64)
    py = np.floor(uv[:, 1]).astype(np.int64)
    in_bounds = in_front & (px >= 0) & (px < w) & (py >= 0) & (py < h)
    visible = np.zeros(len(uv), dtype=bool)
    occluded = np.zeros(len(uv), dtype=bool)
    missing = np.zeros(len(uv), dtype=bool)
    for i in np.where(in_bounds)[0]:
        x, y = int(px[i]), int(py[i])
        x0, x1 = max(0, x - 1), min(w, x + 2)
        y0, y1 = max(0, y - 1), min(h, y + 2)
        patch = render.depth[y0:y1, x0:x1]
        z_surf = float(np.min(patch))
        eps = tol_mm if tol_mm is not None else max(0.4, 0.005 * float(depth[i]))
        if not math.isfinite(z_surf):
            missing[i] = True
        elif float(depth[i]) > z_surf + eps:
            occluded[i] = True
        elif float(depth[i]) < z_surf - eps:
            missing[i] = True
        else:
            visible[i] = True
    return uv, visible, occluded, missing


def curve_distance_2d(
    curve_ref_uv: np.ndarray,
    curve_cand_uv: np.ndarray,
    *,
    subject_height_px: float,
    face_height_px: float | None = None,
) -> dict[str, Any]:
    """Symmetric 2D polyline point-set distance normalized by subject height (and optional face height)."""
    a = np.asarray(curve_ref_uv, dtype=np.float64).reshape(-1, 2)
    b = np.asarray(curve_cand_uv, dtype=np.float64).reshape(-1, 2)
    if len(a) == 0 or len(b) == 0:
        return {"empty": True, "median_px": None, "p95_px": None, "max_px": None}
    d_a2b, _ = cKDTree(b).query(a)
    d_b2a, _ = cKDTree(a).query(b)
    both = np.concatenate([d_a2b, d_b2a])
    med = float(np.median(both))
    p95 = float(np.percentile(both, 95))
    mx = float(np.max(both))
    denom = max(float(subject_height_px), 1.0)
    out: dict[str, Any] = {
        "empty": False,
        "median_px": round(med, 4),
        "p95_px": round(p95, 4),
        "max_px": round(mx, 4),
        "median_norm_subject": round(med / denom, 6),
        "p95_norm_subject": round(p95 / denom, 6),
        "max_norm_subject": round(mx / denom, 6),
    }
    if face_height_px and face_height_px > 1.0:
        out["median_norm_face"] = round(med / float(face_height_px), 6)
        out["max_norm_face"] = round(mx / float(face_height_px), 6)
    return out


def load_binary_mask(path: Path) -> np.ndarray:
    """Load an external alpha or grayscale PNG mask as a boolean (H, W) array."""
    with Image.open(path) as img:
        if "A" in img.getbands():
            arr = np.asarray(img.getchannel("A"), dtype=np.uint8)
        else:
            arr = np.asarray(img.convert("L"), dtype=np.uint8)
    return arr >= 128


def _sample_surface_uniform(mesh: trimesh.Trimesh, n_samples: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Deterministic area-weighted uniform surface sampling (never vertex-only)."""
    areas = np.asarray(mesh.area_faces, dtype=np.float64)
    total = float(areas.sum())
    if total <= 0.0 or len(areas) == 0:
        return np.empty((0, 3), dtype=np.float64), np.empty((0,), dtype=np.int64)
    rng = np.random.default_rng(seed)
    probs = areas / total
    fids = rng.choice(len(areas), size=n_samples, p=probs)
    tris = mesh.triangles[fids]
    r1 = np.sqrt(rng.random(n_samples))
    r2 = rng.random(n_samples)
    w0 = 1.0 - r1
    w1 = r1 * (1.0 - r2)
    w2 = r1 * r2
    pts = w0[:, None] * tris[:, 0, :] + w1[:, None] * tris[:, 1, :] + w2[:, None] * tris[:, 2, :]
    return pts, fids


def _point_to_triangles_exact(points: np.ndarray, triangles: np.ndarray) -> np.ndarray:
    """Vectorized exact Euclidean distance from points (N, 3) to matching triangles (N, K, 3, 3)."""
    # Using trimesh.triangles.closest_point on flattened pairs (N*K, 3) in chunks.
    n, k = triangles.shape[0], triangles.shape[1]
    pts_flat = np.repeat(points, k, axis=0)
    tris_flat = triangles.reshape(n * k, 3, 3)
    closest = trimesh.triangles.closest_point(tris_flat, pts_flat)
    dists = np.linalg.norm(pts_flat - closest, axis=1).reshape(n, k)
    return dists.min(axis=1)


def _surface_to_mesh_distances(
    query_pts: np.ndarray,
    target_mesh: trimesh.Trimesh,
    *,
    seed: int = 42,
) -> tuple[np.ndarray, str]:
    """Distance from uniform surface samples to the continuous target mesh surface."""
    if len(query_pts) == 0:
        return np.empty((0,), dtype=np.float64), "empty"
    if len(target_mesh.faces) <= 40_000:
        _, dists, _ = trimesh.proximity.closest_point(target_mesh, query_pts)
        return np.asarray(dists, dtype=np.float64), "exact_triangle_proximity"
    # For dense 1M-tri meshes, index ALL triangle centroids (100% triangle coverage) plus extra
    # interior samples on unusually large faces (e.g. flat planar bases) so exact triangle hits
    # are guaranteed even for identical dense pairs.
    centers = np.asarray(target_mesh.triangles_center, dtype=np.float64)
    fids = np.arange(len(centers), dtype=np.int64)
    areas = np.asarray(target_mesh.area_faces, dtype=np.float64)
    med_area = float(np.median(areas)) if len(areas) else 0.0
    big_mask = areas > max(med_area * 20.0, 1.0)
    if np.any(big_mask):
        big_fids = np.flatnonzero(big_mask)
        big_areas = areas[big_fids]
        n_extra = min(60_000, max(5_000, int(big_areas.sum() / max(med_area, 1e-3))))
        rng = np.random.default_rng(seed + 101)
        probs = big_areas / float(big_areas.sum())
        chosen = big_fids[rng.choice(len(big_fids), size=n_extra, p=probs)]
        tris = target_mesh.triangles[chosen]
        r1 = np.sqrt(rng.random(n_extra))
        r2 = rng.random(n_extra)
        extra_pts = (1.0 - r1)[:, None] * tris[:, 0] + (r1 * (1.0 - r2))[:, None] * tris[:, 1] + (r1 * r2)[:, None] * tris[:, 2]
        index_pts = np.vstack([centers, extra_pts])
        index_fids = np.concatenate([fids, chosen])
    else:
        index_pts = centers
        index_fids = fids

    tree = cKDTree(index_pts)
    k = min(16, len(index_pts))
    _, idx = tree.query(query_pts, k=k, workers=-1)
    if k == 1:
        idx = idx[:, None]
    cand_tris = target_mesh.triangles[index_fids[idx]]
    dists = np.empty(len(query_pts), dtype=np.float64)
    step = 4096
    for s in range(0, len(query_pts), step):
        e = min(s + step, len(query_pts))
        dists[s:e] = _point_to_triangles_exact(query_pts[s:e], cand_tris[s:e])
    return dists, "all_faces_knn_exact_triangle_proximity"


def _region_mask(points: np.ndarray, spec: dict[str, Any]) -> np.ndarray:
    if "bbox_min" in spec and "bbox_max" in spec:
        lo = np.asarray(spec["bbox_min"], dtype=np.float64)
        hi = np.asarray(spec["bbox_max"], dtype=np.float64)
        return np.all((points >= lo) & (points <= hi), axis=1)
    if "center" in spec and "radius" in spec:
        c = np.asarray(spec["center"], dtype=np.float64)
        r = float(spec["radius"])
        return np.linalg.norm(points - c, axis=1) <= r
    raise ValueError(f"Unsupported region spec: {spec}")


def surface_distance_3d(
    ref_mesh: trimesh.Trimesh,
    cand_mesh: trimesh.Trimesh,
    *,
    regions: dict[str, dict[str, Any]] | None = None,
    n_samples: int = 20_000,
    seed: int = 42,
) -> dict[str, Any]:
    """Bidirectional 3D surface distance in mm using uniform area-weighted surface sampling."""
    pts_ref, _ = _sample_surface_uniform(ref_mesh, n_samples, seed)
    pts_cand, _ = _sample_surface_uniform(cand_mesh, n_samples, seed + 1)
    d_r2c, m1 = _surface_to_mesh_distances(pts_ref, cand_mesh, seed=seed + 2)
    d_c2r, m2 = _surface_to_mesh_distances(pts_cand, ref_mesh, seed=seed + 3)

    def _stats(a: np.ndarray, b: np.ndarray) -> dict[str, Any]:
        both = np.concatenate([a, b]) if (len(a) or len(b)) else np.empty((0,), dtype=np.float64)
        if len(both) == 0:
            return {"sample_count_ref": 0, "sample_count_cand": 0, "median_mm": None, "p95_mm": None, "max_mm": None}
        return {
            "sample_count_ref": int(len(a)),
            "sample_count_cand": int(len(b)),
            "median_mm": round(float(np.median(both)), 5),
            "p95_mm": round(float(np.percentile(both, 95)), 5),
            "max_mm": round(float(np.max(both)), 5),
            "ref_to_cand_max_mm": round(float(np.max(a)), 5) if len(a) else None,
            "cand_to_ref_max_mm": round(float(np.max(b)), 5) if len(b) else None,
            "max_is_sampled": True,
        }

    reg_out: dict[str, Any] = {}
    for name, spec in (regions or {}).items():
        m_ref = _region_mask(pts_ref, spec)
        m_cand = _region_mask(pts_cand, spec)
        reg_out[name] = _stats(d_r2c[m_ref], d_c2r[m_cand])

    return {
        "sampling": "uniform_surface_area",
        "samples_per_mesh": int(n_samples),
        "distance_method": m1 if m1 == m2 else f"{m1}+{m2}",
        "max_is_sampled": True,
        "global": _stats(d_r2c, d_c2r),
        "regions": reg_out,
    }


def _save_overlay(
    ref_render: RenderResult,
    cand_render: RenderResult,
    out_path: Path,
    landmarks_ref: list[dict[str, Any]] | None = None,
    landmarks_cand: list[dict[str, Any]] | None = None,
) -> None:
    """Save side-by-side [ref | cand | contour overlay] comparison image."""
    c_ref = _silhouette_contour(ref_render.mask)
    c_cand = _silhouette_contour(cand_render.mask)
    overlay = (0.5 * ref_render.rgb.astype(np.float32) + 0.5 * cand_render.rgb.astype(np.float32)).astype(np.uint8)
    only_ref = c_ref & ~c_cand
    only_cand = c_cand & ~c_ref
    both = c_ref & c_cand
    overlay[only_ref] = [20, 210, 60]     # green = reference contour only
    overlay[only_cand] = [230, 30, 170]   # magenta = candidate contour only
    overlay[both] = [245, 210, 30]        # yellow = exact overlap

    panel = np.concatenate([ref_render.rgb, cand_render.rgb, overlay], axis=1)
    img = Image.fromarray(panel)
    draw = ImageDraw.Draw(img)
    w = ref_render.rgb.shape[1]
    for lm in (landmarks_ref or []):
        if lm.get("visible"):
            u, v = lm["uv"]
            draw.ellipse((2 * w + u - 3, v - 3, 2 * w + u + 3, v + 3), outline=(0, 220, 0), width=1)
    for lm in (landmarks_cand or []):
        if lm.get("visible"):
            u, v = lm["uv"]
            draw.ellipse((2 * w + u - 2, v - 2, 2 * w + u + 2, v + 2), fill=(240, 20, 180))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def evaluate_candidate(
    ref_mesh: trimesh.Trimesh,
    cand_mesh: trimesh.Trimesh,
    cameras: list[PinholeCamera],
    *,
    global_transform: np.ndarray | None = None,
    world_up_transform: np.ndarray | None = None,
    regions: dict[str, dict[str, Any]] | None = None,
    landmarks_3d: list[dict[str, Any]] | None = None,
    curves_3d: list[dict[str, Any]] | None = None,
    face_regions: set[str] | None = None,
    n_samples_3d: int = 20_000,
    seed: int = 42,
    out_dir: Path | None = None,
    case_id: str = "custom",
    visibility_scope: str = "private",
    defect_contour_px_threshold: float = 2.5,
    defect_3d_mm_threshold: float = 0.5,
    manifest_base_dir: Path | None = None,
) -> dict[str, Any]:
    """Compare a candidate mesh against a known reference using ONE global transform across all views.

    No per-region realignment is permitted. Used vs holdout views and visible vs occluded
    observations are always reported separately.
    """
    t_global = np.eye(4, dtype=np.float64) if global_transform is None else np.asarray(global_transform, dtype=np.float64)
    if t_global.shape != (4, 4):
        raise ValueError("global_transform must be a 4x4 matrix.")
    t_up = np.eye(4, dtype=np.float64) if world_up_transform is None else np.asarray(world_up_transform, dtype=np.float64)
    cand_aligned = cand_mesh.copy()
    if not np.allclose(t_global, np.eye(4)):
        cand_aligned.apply_transform(t_global)

    face_set = face_regions or {"face", "nose_lips"}
    lm_list = list(landmarks_3d or [])
    lm_pts_ref = np.asarray([lm["xyz_mm"] for lm in lm_list], dtype=np.float64) if lm_list else np.empty((0, 3))
    lm_pts_cand = (
        (lm_pts_ref @ t_global[:3, :3].T + t_global[:3, 3]) if len(lm_pts_ref) else np.empty((0, 3))
    )

    ref_tri_centers = np.asarray(ref_mesh.triangles_center, dtype=np.float64)
    seen_faces_used = np.zeros(len(ref_mesh.faces), dtype=bool)
    seen_faces_by_holdout: dict[str, np.ndarray] = {}

    per_view: list[dict[str, Any]] = []
    for cam in cameras:
        r_ref = render_pinhole(ref_mesh, cam)
        r_cand = render_pinhole(cand_aligned, cam)
        ref_mask = r_ref.mask
        if cam.mask_path:
            mp = Path(cam.mask_path)
            if not mp.is_absolute() and manifest_base_dir is not None:
                mp = manifest_base_dir / mp
            if mp.is_file():
                ref_mask = load_binary_mask(mp)
        subj_h = cam.subject_height_px or subject_height_from_mask(ref_mask)
        cm = contour_metrics(ref_mask, r_cand.mask, subject_height_px=subj_h)

        # Track face visibility in reference mesh to detect unobserved/ambiguous regions.
        vis_fids = r_ref.face_id[r_ref.mask]
        if cam.split == "used":
            if len(vis_fids):
                seen_faces_used[vis_fids] = True
        else:
            seen_h = np.zeros(len(ref_mesh.faces), dtype=bool)
            if len(vis_fids):
                seen_h[vis_fids] = True
            seen_faces_by_holdout[cam.id] = seen_h

        # Landmarks: separate visible vs occluded observations; normalize by subject and face height.
        lm_vis_errs: list[float] = []
        lm_face_errs: list[float] = []
        lm_vis_records: list[dict[str, Any]] = []
        lm_occl_records: list[dict[str, Any]] = []
        lm_cand_records: list[dict[str, Any]] = []

        face_h = cam.face_height_px
        if len(lm_list):
            uv_ref, vis_ref, occ_ref, _ = check_points_visibility(lm_pts_ref, cam, r_ref)
            uv_cand, vis_cand, occ_cand, miss_cand = check_points_visibility(lm_pts_cand, cam, r_cand)
            if face_h is None:
                face_vs = [float(uv_ref[i, 1]) for i, lm in enumerate(lm_list)
                           if lm.get("region") in face_set and vis_ref[i]]
                if len(face_vs) >= 2 and (max(face_vs) - min(face_vs)) > 1.0:
                    face_h = float(max(face_vs) - min(face_vs))
            for i, lm in enumerate(lm_list):
                err_px = float(np.linalg.norm(uv_cand[i] - uv_ref[i]))
                rec = {
                    "id": lm["id"],
                    "region": lm.get("region", "global"),
                    "uv": [round(float(uv_ref[i, 0]), 3), round(float(uv_ref[i, 1]), 3)],
                    "cand_uv": [round(float(uv_cand[i, 0]), 3), round(float(uv_cand[i, 1]), 3)],
                    "visible": bool(vis_ref[i]),
                    "occluded": bool(occ_ref[i]),
                    "cand_visible": bool(vis_cand[i]),
                    "cand_occluded": bool(occ_cand[i]),
                    "cand_missing_surface": bool(miss_cand[i]),
                    "visibility_mismatch": bool(vis_ref[i] != vis_cand[i] or miss_cand[i]),
                    "error_px": round(err_px, 4),
                    "error_norm_subject": round(err_px / max(subj_h, 1.0), 6),
                }
                if face_h and lm.get("region") in face_set:
                    rec["error_norm_face"] = round(err_px / max(face_h, 1.0), 6)
                lm_cand_records.append({"uv": rec["cand_uv"], "visible": bool(vis_cand[i])})
                if vis_ref[i]:
                    lm_vis_records.append(rec)
                    lm_vis_errs.append(err_px)
                    if lm.get("region") in face_set:
                        lm_face_errs.append(err_px)
                else:
                    lm_occl_records.append(rec)

        # Optional 3D curves projected and separated into visible vs occluded segments.
        curve_records: list[dict[str, Any]] = []
        for cv in (curves_3d or []):
            pts_c_ref = np.asarray(cv["points_xyz_mm"], dtype=np.float64).reshape(-1, 3)
            pts_c_cand = pts_c_ref @ t_global[:3, :3].T + t_global[:3, 3]
            uv_cr, vis_cr, occ_cr, _ = check_points_visibility(pts_c_ref, cam, r_ref)
            uv_cc, vis_cc, _, _ = check_points_visibility(pts_c_cand, cam, r_cand)
            reg_c = str(cv.get("region", "global"))
            fh = face_h if (face_h and reg_c in face_set) else None
            vis_idx = vis_cr & vis_cc
            dist_c = curve_distance_2d(
                uv_cr[vis_idx], uv_cc[vis_idx], subject_height_px=subj_h, face_height_px=fh
            ) if np.any(vis_idx) else {"empty": True, "median_px": None, "p95_px": None, "max_px": None}
            curve_records.append({
                "id": cv["id"],
                "region": reg_c,
                "visible_points": int(np.sum(vis_cr)),
                "occluded_points": int(np.sum(occ_cr)),
                "distance": dist_c,
            })

        overlay_path = None
        if out_dir is not None:
            ov = out_dir / "overlays" / f"{cam.id}_overlay.png"
            _save_overlay(r_ref, r_cand, ov, lm_vis_records, lm_cand_records)
            overlay_path = str(ov)

        lm_summary: dict[str, Any] = {
            "visible_count": len(lm_vis_records),
            "occluded_count": len(lm_occl_records),
            "visibility_mismatches": sum(1 for r in lm_vis_records + lm_occl_records if r["visibility_mismatch"]),
            "visible_median_px": round(float(np.median(lm_vis_errs)), 4) if lm_vis_errs else None,
            "visible_p95_px": round(float(np.percentile(lm_vis_errs, 95)), 4) if lm_vis_errs else None,
            "visible_max_px": round(float(np.max(lm_vis_errs)), 4) if lm_vis_errs else None,
            "visible_median_norm_subject": round(float(np.median(lm_vis_errs)) / max(subj_h, 1.0), 6) if lm_vis_errs else None,
            "face_height_px": round(face_h, 3) if face_h else None,
            "face_visible_median_norm_face": (
                round(float(np.median(lm_face_errs)) / max(face_h, 1.0), 6)
                if (lm_face_errs and face_h) else None
            ),
            "face_visible_max_norm_face": (
                round(float(np.max(lm_face_errs)) / max(face_h, 1.0), 6)
                if (lm_face_errs and face_h) else None
            ),
            "visible": lm_vis_records,
            "occluded": lm_occl_records,
        }

        per_view.append({
            "id": cam.id,
            "split": cam.split,
            "pose_source": cam.pose_source,
            "focal_source": cam.focal_source,
            "contour": cm,
            "landmarks": lm_summary,
            "curves": curve_records,
            "overlay_png": overlay_path,
        })

    # Summarize 2D metrics separately for used vs holdout views.
    def _agg_split(split_name: str) -> dict[str, Any]:
        vs = [v for v in per_view if v["split"] == split_name]
        if not vs:
            return {"count": 0}
        c_max = [v["contour"]["max_px"] for v in vs if v["contour"]["max_px"] is not None]
        c_p95 = [v["contour"]["p95_px"] for v in vs if v["contour"]["p95_px"] is not None]
        c_med = [v["contour"]["median_px"] for v in vs if v["contour"]["median_px"] is not None]
        c_max_n = [v["contour"]["max_norm_subject"] for v in vs if v["contour"]["max_norm_subject"] is not None]
        ious = [v["contour"]["iou"] for v in vs]
        lm_max = [v["landmarks"]["visible_max_px"] for v in vs if v["landmarks"]["visible_max_px"] is not None]
        return {
            "count": len(vs),
            "view_ids": [v["id"] for v in vs],
            "mean_iou": round(float(np.mean(ious)), 6),
            "contour_median_px": round(float(np.median(c_med)), 4) if c_med else None,
            "contour_p95_px": round(float(np.max(c_p95)), 4) if c_p95 else None,
            "contour_max_px": round(float(np.max(c_max)), 4) if c_max else None,
            "contour_max_norm_subject": round(float(np.max(c_max_n)), 6) if c_max_n else None,
            "landmark_visible_max_px": round(float(np.max(lm_max)), 4) if lm_max else None,
        }

    used_agg = _agg_split("used")
    holdout_agg = _agg_split("holdout")
    metrics_3d = surface_distance_3d(ref_mesh, cand_aligned, regions=regions, n_samples=n_samples_3d, seed=seed)

    # Identify unobserved / ambiguous regions under 'used' views and which holdout view distinguishes them.
    ambiguous_regions: list[dict[str, Any]] = []
    for name, spec in (regions or {}).items():
        rmask = _region_mask(ref_tri_centers, spec)
        total_faces = int(np.sum(rmask))
        if total_faces == 0:
            continue
        vis_used_frac = float(np.sum(rmask & seen_faces_used) / total_faces)
        distinguishing = []
        for h_id, h_seen in seen_faces_by_holdout.items():
            frac = float(np.sum(rmask & h_seen) / total_faces)
            if frac > 0.05:
                distinguishing.append({"view_id": h_id, "visible_fraction": round(frac, 4)})
        reg_3d = metrics_3d["regions"].get(name, {})
        if vis_used_frac < 0.05:
            ambiguous_regions.append({
                "region": name,
                "used_visible_fraction": round(vis_used_frac, 4),
                "distinguishing_holdout_views": distinguishing,
                "region_3d_max_mm": reg_3d.get("max_mm"),
                "recommendation": (
                    f"Add view(s) {[d['view_id'] for d in distinguishing]} or a direct 3D measurement to resolve '{name}'."
                    if distinguishing else f"Region '{name}' is unobserved in all views; add a dedicated viewpoint or caliper check."
                ),
            })

    defect_flags: list[str] = []
    if used_agg.get("contour_max_px") is not None and used_agg["contour_max_px"] > defect_contour_px_threshold:
        defect_flags.append(f"used_contour_max_px={used_agg['contour_max_px']}")
    if holdout_agg.get("contour_max_px") is not None and holdout_agg["contour_max_px"] > defect_contour_px_threshold:
        defect_flags.append(f"holdout_contour_max_px={holdout_agg['contour_max_px']}")
    g3d = metrics_3d["global"]
    if g3d.get("max_mm") is not None and g3d["max_mm"] > defect_3d_mm_threshold:
        defect_flags.append(f"3d_global_max_mm={g3d['max_mm']}")
    for rname, rstat in metrics_3d["regions"].items():
        if rstat.get("max_mm") is not None and rstat["max_mm"] > defect_3d_mm_threshold:
            defect_flags.append(f"3d_region[{rname}]_max_mm={rstat['max_mm']}")

    report = {
        "ok": True,
        "tool": "u1-eval",
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "visibility_scope": visibility_scope,
        "camera_convention": CAMERA_CONVENTION,
        "single_global_transform_enforced": True,
        "global_transform": t_global.tolist(),
        "world_up_transform": t_up.tolist(),
        "summary": {
            "used": used_agg,
            "holdout": holdout_agg,
            "surface_3d_global": g3d,
            "defect_detected": bool(defect_flags),
            "defect_flags": defect_flags,
        },
        "surface_3d": metrics_3d,
        "ambiguous_regions": ambiguous_regions,
        "views": per_view,
        "cameras_manifest": [c.to_dict() for c in cameras],
    }
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "eval_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


# ---------------------------------------------------------------------------
# P0 Synthetic Test Cases (Asymmetric CAD Gear + Known-Mesh Sculpture)
# ---------------------------------------------------------------------------


def build_asymmetric_gear_mesh(
    *,
    num_teeth: int = 16,
    outer_radius_mm: float = 30.0,
    root_radius_mm: float = 24.0,
    thickness_mm: float = 12.0,
    bore_radius_mm: float = 8.0,
    keyway_width_mm: float = 5.0,
    keyway_depth_mm: float = 2.5,
    missing_tooth_index: int | None = None,
) -> tuple[trimesh.Trimesh, dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Build an exact watertight asymmetric spur gear (keyway + index hole) via manifold3d."""
    import manifold3d as md

    # Build 2D outer gear contour cleanly (64 segments around 16 teeth -> crisp trapezoidal flanks).
    pts: list[tuple[float, float]] = []
    step = 2.0 * math.pi / num_teeth
    for i in range(num_teeth):
        a0 = i * step
        a1 = a0 + 0.18 * step
        a2 = a0 + 0.30 * step
        a3 = a0 + 0.56 * step
        a4 = a0 + 0.68 * step
        r_tip = root_radius_mm if (missing_tooth_index is not None and i == missing_tooth_index) else outer_radius_mm
        for ang, rad in [(a0, root_radius_mm), (a1, root_radius_mm), (a2, r_tip), (a3, r_tip), (a4, root_radius_mm)]:
            pts.append((rad * math.cos(ang), rad * math.sin(ang)))

    # Extrude outer gear polygon directly with manifold3d CrossSection (watertight, zero self-intersections).
    outer_cs = md.CrossSection([np.asarray(pts, dtype=np.float64)])
    gear = md.Manifold.extrude(outer_cs, thickness_mm)

    # Subtract central bore + asymmetric keyway at +X + asymmetric quadrant index hole at (15.5, 6.0).
    bore = md.Manifold.cylinder(thickness_mm + 4.0, bore_radius_mm, bore_radius_mm, 48).translate((0.0, 0.0, -2.0))
    keyway = md.Manifold.cube((bore_radius_mm + keyway_depth_mm, keyway_width_mm, thickness_mm + 4.0), False).translate(
        (0.0, -keyway_width_mm / 2.0, -2.0)
    )
    index_hole = md.Manifold.cylinder(thickness_mm + 4.0, 2.5, 2.5, 32).translate((15.5, 6.0, -2.0))
    solid = gear - bore - keyway - index_hole
    raw = solid.to_mesh()
    mesh = trimesh.Trimesh(raw.vert_properties[:, :3], raw.tri_verts, process=False)

    # Compute exact bounding box around tooth 0 (angle ~0.43 * step) and keyway / index hole.
    t0_ang = 0.43 * step
    t0_cx = (outer_radius_mm - 2.0) * math.cos(t0_ang)
    t0_cy = (outer_radius_mm - 2.0) * math.sin(t0_ang)
    regions = {
        "tooth_0": {"center": [t0_cx, t0_cy, thickness_mm / 2.0], "radius": 6.5},
        "keyway": {"bbox_min": [bore_radius_mm - 1.0, -keyway_width_mm, -0.5],
                   "bbox_max": [bore_radius_mm + keyway_depth_mm + 1.5, keyway_width_mm, thickness_mm + 0.5]},
        "index_hole": {"center": [15.5, 6.0, thickness_mm / 2.0], "radius": 4.0},
        "teeth_ring": {"bbox_min": [-outer_radius_mm - 1, -outer_radius_mm - 1, -0.5],
                       "bbox_max": [outer_radius_mm + 1, outer_radius_mm + 1, thickness_mm + 0.5]},
    }
    landmarks = [
        {"id": "tooth_0_tip_top", "region": "tooth_0", "xyz_mm": [outer_radius_mm * math.cos(t0_ang), outer_radius_mm * math.sin(t0_ang), thickness_mm]},
        {"id": "keyway_corner_top", "region": "keyway", "xyz_mm": [bore_radius_mm + keyway_depth_mm, keyway_width_mm / 2.0, thickness_mm]},
        {"id": "index_hole_rim_top", "region": "index_hole", "xyz_mm": [18.0, 6.0, thickness_mm]},
        {"id": "tooth_8_tip_top", "region": "teeth_ring", "xyz_mm": [outer_radius_mm * math.cos(8.43 * step), outer_radius_mm * math.sin(8.43 * step), thickness_mm]},
        {"id": "tooth_4_tip_bot", "region": "teeth_ring", "xyz_mm": [outer_radius_mm * math.cos(4.43 * step), outer_radius_mm * math.sin(4.43 * step), 0.0]},
    ]
    return mesh, regions, landmarks


def build_synthetic_sculpture_mesh(
    *,
    nose_offset_mm: float = 0.0,
    rear_bun_scale: float = 1.0,
) -> tuple[trimesh.Trimesh, dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Build a lightweight watertight asymmetric bust sculpture with known face & rear regions."""
    import manifold3d as md

    def _to_md(t: trimesh.Trimesh):
        return md.Manifold(md.Mesh(
            np.ascontiguousarray(t.vertices, dtype=np.float32),
            np.ascontiguousarray(t.faces, dtype=np.uint32),
        ))

    # Pedestal + torso + neck + slightly turned asymmetric head + nose/lips + rear bun + right-temple crest.
    base = trimesh.creation.cylinder(radius=28.0, height=12.0, sections=40).apply_translation([0.0, 0.0, 6.0])
    torso = trimesh.creation.icosphere(subdivisions=3, radius=1.0)
    torso.apply_scale([34.0, 22.0, 32.0])
    torso.apply_translation([0.0, 0.0, 40.0])
    neck = trimesh.creation.cylinder(radius=11.0, height=24.0, sections=28).apply_translation([0.0, 0.0, 74.0])
    head = trimesh.creation.icosphere(subdivisions=3, radius=1.0)
    head.apply_scale([18.5, 22.0, 25.0])
    head.apply_translation([1.0, -2.0, 106.0])
    # Facial features facing -Y.
    nose = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
    nose.apply_scale([3.6, 5.5 + nose_offset_mm, 5.0])
    nose.apply_translation([1.0, -23.5 - nose_offset_mm * 0.5, 106.0])
    lips = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
    lips.apply_scale([6.5, 3.2, 2.4])
    lips.apply_translation([1.0, -22.0, 96.5])
    # Asymmetric right-side hair crest (+X) and rear chignon (+Y).
    crest = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
    crest.apply_scale([8.0, 9.0, 12.0])
    crest.apply_translation([18.0, 1.0, 118.0])
    bun = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
    bun.apply_scale([13.0 * rear_bun_scale, 13.0 * rear_bun_scale, 14.0 * rear_bun_scale])
    bun.apply_translation([-3.0, 21.0, 114.0])

    parts = [_to_md(p) for p in (base, torso, neck, head, nose, lips, crest, bun)]
    united = parts[0]
    for p in parts[1:]:
        united = united + p
    united = united.trim_by_plane((0.0, 0.0, 1.0), 0.0)
    raw = united.to_mesh()
    mesh = trimesh.Trimesh(raw.vert_properties[:, :3], raw.tri_verts, process=False)

    regions = {
        "face": {"bbox_min": [-18.0, -32.0, 86.0], "bbox_max": [20.0, -6.0, 126.0]},
        "nose_lips": {"bbox_min": [-9.0, -32.0, 92.0], "bbox_max": [11.0, -18.0, 114.0]},
        "rear_bun": {"bbox_min": [-20.0, 10.0, 96.0], "bbox_max": [15.0, 40.0, 134.0]},
        "base": {"bbox_min": [-32.0, -32.0, -0.5], "bbox_max": [32.0, 32.0, 14.0]},
    }
    landmarks = [
        {"id": "brow_top", "region": "face", "xyz_mm": [1.0, -20.5, 117.0]},
        {"id": "nose_tip", "region": "nose_lips", "xyz_mm": [1.0, -29.0, 106.0]},
        {"id": "lips_center", "region": "nose_lips", "xyz_mm": [1.0, -25.2, 96.5]},
        {"id": "chin_tip", "region": "face", "xyz_mm": [1.0, -18.0, 86.5]},
        {"id": "rear_bun_apex", "region": "rear_bun", "xyz_mm": [-3.0, 34.0, 114.0]},
        {"id": "base_front", "region": "base", "xyz_mm": [0.0, -28.0, 6.0]},
    ]
    return mesh, regions, landmarks


def default_rig_for_mesh(
    mesh: trimesh.Trimesh,
    *,
    width: int = 256,
    height: int = 256,
    hfov_deg: float = 42.0,
    front_only_used: bool = False,
) -> list[PinholeCamera]:
    """Generate a calibrated perspective camera rig with both used and holdout viewpoints."""
    center = mesh.bounds.mean(axis=0)
    radius = float(np.linalg.norm(mesh.extents) * 0.5)
    dist = max(radius * 3.1, 60.0)
    specs = [
        ("front", (0.0, -dist, dist * 0.18), "used"),
        ("oblique_right", (dist * 0.72, -dist * 0.68, dist * 0.42), "holdout" if front_only_used else "used"),
        ("top_oblique", (dist * 0.25, -dist * 0.55, dist * 0.85), "holdout" if front_only_used else "used"),
        ("holdout_rear", (0.0, dist, dist * 0.22), "holdout"),
        ("holdout_left", (-dist * 0.88, -dist * 0.35, dist * 0.30), "holdout"),
    ]
    return [
        make_look_at_camera(cid, center + np.asarray(offset), center, width=width, height=height,
                            hfov_deg=hfov_deg, split=split)
        for cid, offset, split in specs
    ]


def run_synthetic_suite(out_dir: Path | None = None, *, size: int = 224, n_samples_3d: int = 12_000) -> dict[str, Any]:
    """Run P0 acceptance benchmarks: identity, wrong pose, missing tooth, and holdout-only rear defect."""
    gear_ref, gear_regions, gear_lms = build_asymmetric_gear_mesh()
    gear_missing, _, _ = build_asymmetric_gear_mesh(missing_tooth_index=0)
    gear_cams = default_rig_for_mesh(gear_ref, width=size, height=size)

    gear_ident = evaluate_candidate(
        gear_ref, gear_ref, gear_cams, regions=gear_regions, landmarks_3d=gear_lms,
        n_samples_3d=n_samples_3d, out_dir=(out_dir / "gear_identity") if out_dir else None,
        case_id="asymmetric_gear_identity", visibility_scope="public",
    )
    wrong_rot = trimesh.transformations.rotation_matrix(math.radians(22.5), [0.0, 0.0, 1.0])
    gear_wrong_pose = evaluate_candidate(
        gear_ref, gear_ref, gear_cams, global_transform=wrong_rot, regions=gear_regions, landmarks_3d=gear_lms,
        n_samples_3d=n_samples_3d, out_dir=(out_dir / "gear_wrong_pose") if out_dir else None,
        case_id="asymmetric_gear_wrong_pose", visibility_scope="public",
    )
    gear_defect = evaluate_candidate(
        gear_ref, gear_missing, gear_cams, regions=gear_regions, landmarks_3d=gear_lms,
        n_samples_3d=n_samples_3d, out_dir=(out_dir / "gear_missing_tooth") if out_dir else None,
        case_id="asymmetric_gear_missing_tooth", visibility_scope="public",
    )

    sculp_ref, sculp_regions, sculp_lms = build_synthetic_sculpture_mesh()
    sculp_rear_defect, _, _ = build_synthetic_sculpture_mesh(rear_bun_scale=0.55)
    sculp_cams = default_rig_for_mesh(sculp_ref, width=size, height=size, front_only_used=True)
    sculp_holdout = evaluate_candidate(
        sculp_ref, sculp_rear_defect, sculp_cams, regions=sculp_regions, landmarks_3d=sculp_lms,
        n_samples_3d=n_samples_3d, out_dir=(out_dir / "sculpture_holdout_defect") if out_dir else None,
        case_id="synthetic_sculpture_holdout_defect", visibility_scope="public",
    )

    checks = {
        "identity_within_raster_tol": (
            gear_ident["summary"]["used"]["contour_max_px"] == 0.0
            and gear_ident["summary"]["surface_3d_global"]["max_mm"] < 1e-4
        ),
        "wrong_pose_separated": (
            gear_wrong_pose["summary"]["used"]["landmark_visible_max_px"] > 5.0
            and gear_wrong_pose["summary"]["surface_3d_global"]["max_mm"] > 2.0
        ),
        "missing_tooth_detected": (
            gear_defect["summary"]["defect_detected"]
            and gear_defect["surface_3d"]["regions"]["tooth_0"]["max_mm"] > 4.0
        ),
        "holdout_defect_flagged_with_ambiguity": (
            sculp_holdout["summary"]["used"]["contour_max_px"] == 0.0
            and sculp_holdout["summary"]["holdout"]["contour_max_px"] > 3.0
            and any(a["region"] == "rear_bun" for a in sculp_holdout["ambiguous_regions"])
        ),
    }
    return {
        "ok": all(checks.values()),
        "tool": "u1-eval",
        "suite": "p0_synthetic",
        "checks": checks,
        "cases": {
            "gear_identity": gear_ident["summary"],
            "gear_wrong_pose": gear_wrong_pose["summary"],
            "gear_missing_tooth": {
                **gear_defect["summary"],
                "tooth_0_3d": gear_defect["surface_3d"]["regions"]["tooth_0"],
            },
            "sculpture_holdout_defect": {
                **sculp_holdout["summary"],
                "ambiguous_regions": sculp_holdout["ambiguous_regions"],
            },
        },
    }


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    parser = argparse.ArgumentParser(prog="u1 eval", allow_abbrev=False)
    sub = parser.add_subparsers(dest="action", required=True)

    s_bench = sub.add_parser("benchmark", help="run P0 synthetic validation suite (gear + sculpture)")
    s_bench.add_argument("-d", "--out-dir", type=Path, default=None)
    s_bench.add_argument("--size", type=int, default=224)
    s_bench.add_argument("--samples-3d", type=int, default=12000)

    s_cmp = sub.add_parser("compare", help="compare candidate mesh against reference across calibrated perspective cameras")
    s_cmp.add_argument("reference", type=Path)
    s_cmp.add_argument("candidate", type=Path)
    s_cmp.add_argument("-d", "--out-dir", type=Path, default=None)
    s_cmp.add_argument("--cameras", type=Path, default=None, help="optional P0/P1 camera manifest JSON")
    s_cmp.add_argument("--size", type=int, default=320)
    s_cmp.add_argument("--samples-3d", type=int, default=20000)
    s_cmp.add_argument("--case-id", default="mesh_compare")
    s_cmp.add_argument("--scope", choices=("private", "public"), default="private")

    args = parser.parse_args(argv)
    try:
        if args.action == "benchmark":
            return emit(run_synthetic_suite(args.out_dir, size=args.size, n_samples_3d=args.samples_3d))
        ref = load_mesh(args.reference.resolve())
        cand = load_mesh(args.candidate.resolve())
        regions = None
        landmarks = None
        curves = None
        world_up = None
        base_dir = None
        if args.cameras:
            cam_path = args.cameras.resolve()
            base_dir = cam_path.parent
            spec = json.loads(cam_path.read_text(encoding="utf-8-sig"))
            cameras = [PinholeCamera.from_dict(c) for c in spec["views"]]
            regions = spec.get("regions")
            landmarks = spec.get("landmarks_3d")
            curves = spec.get("curves_3d")
            if spec.get("world_up_transform") is not None:
                world_up = np.asarray(spec["world_up_transform"], dtype=np.float64)
        else:
            cameras = default_rig_for_mesh(ref, width=args.size, height=args.size)
        return emit(evaluate_candidate(
            ref, cand, cameras, world_up_transform=world_up, regions=regions, landmarks_3d=landmarks,
            curves_3d=curves, n_samples_3d=args.samples_3d, out_dir=args.out_dir, case_id=args.case_id,
            visibility_scope=args.scope, manifest_base_dir=base_dir,
        ))
    except Exception as exc:
        return emit({"ok": False, "tool": "u1-eval", "error": str(exc)})
