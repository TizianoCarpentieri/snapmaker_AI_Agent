"""Isolated PyTorch GPU worker for P1: Pixal3D MV (shape-only) and MapAnything (Apache 2.0).

Runs inside the isolated venv (e.g. D:\\u1_ai3d_cache\\venv-ai3d-mv), never in core .venv.
Emits a single structured JSON payload on stdout; all library logs go to stderr.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path
from typing import Any

# Prevent src/u1tools/profile.py (and sibling tool modules) from shadowing stdlib modules when
# invoked directly as `python src/u1tools/pixal3d_mv_worker.py`.
_THIS_DIR = str(Path(__file__).resolve().parent)
sys.path[:] = [p for p in sys.path if p and str(Path(p).resolve()) != _THIS_DIR]

# Configure runtime env before importing torch / pixal3d / flex_gemm.
os.environ.setdefault("ATTN_BACKEND", "sdpa")
os.environ.setdefault("SPARSE_ATTN_BACKEND", "sdpa")
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
os.environ.setdefault("FLEX_GEMM_AUTOTUNER_VERBOSE", "0")
os.environ.setdefault("OPENCV_IO_ENABLE_OPENEXR", "1")


def _configure_cache_env(cache_root: Path) -> None:
    cache_root = cache_root.resolve()
    hf_home = cache_root / "hf_cache"
    torch_home = cache_root / "torch_cache"
    tmp_dir = cache_root / "tmp"
    for d in (hf_home, hf_home / "hub", torch_home, tmp_dir):
        d.mkdir(parents=True, exist_ok=True)
    os.environ["HF_HOME"] = str(hf_home)
    os.environ["HUGGINGFACE_HUB_CACHE"] = str(hf_home / "hub")
    os.environ["TORCH_HOME"] = str(torch_home)
    os.environ["FLEX_GEMM_AUTOTUNE_CACHE_PATH"] = str(tmp_dir / "flex_gemm_autotune_cache.json")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _git_rev(repo_dir: Path) -> str | None:
    if not (repo_dir / ".git").exists():
        return None
    try:
        out = subprocess.check_output(
            ["git", "-C", str(repo_dir), "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        )
        return out.strip() or None
    except Exception:
        return None


def _cmd_smoke(args: argparse.Namespace) -> dict[str, Any]:
    _configure_cache_env(args.cache_dir)
    mods: dict[str, Any] = {}
    for name in ("torch", "triton", "flex_gemm", "cumesh", "o_voxel", "natten", "pixal3d", "mapanything"):
        try:
            m = __import__(name)
            mods[name] = {"ok": True, "version": getattr(m, "__version__", None)}
        except Exception as exc:
            mods[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    gpu: dict[str, Any] = {"cuda_available": False}
    if mods.get("torch", {}).get("ok"):
        import torch

        gpu["torch_cuda"] = torch.version.cuda
        gpu["cuda_available"] = bool(torch.cuda.is_available())
        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            gpu["device_name"] = props.name
            gpu["vram_mib"] = int(props.total_memory // (1024 * 1024))
            gpu["compute_capability"] = f"{props.major}.{props.minor}"

    weights_root = args.cache_dir / "weights"
    pixal_dir = weights_root / "pixal3d_mv"
    dinov3_dir = weights_root / "dinov3_vitl16"
    map_dir = weights_root / "map_anything_apache"
    req_mv = [
        "ckpts/ss_dec_conv3d_16l8_fp16.safetensors",
        "ckpts/ss_flow_img_dit_1_3B_64_bf16_mv.safetensors",
        "ckpts/shape_dec_next_dc_f16c32_fp16.safetensors",
        "ckpts/slat_flow_img2shape_dit_1_3B_512_bf16_mv.safetensors",
        "ckpts/slat_flow_img2shape_dit_1_3B_1024_bf16_mv.safetensors",
    ]
    missing_mv = [r for r in req_mv if not (pixal_dir / r).is_file()]
    weights = {
        "pixal3d_mv_ok": not missing_mv and (pixal_dir / "pipeline_mv.json").is_file(),
        "pixal3d_mv_missing": missing_mv,
        "dinov3_ok": (dinov3_dir / "config.json").is_file() and any(dinov3_dir.glob("*.safetensors")),
        "mapanything_ok": (map_dir / "config.json").is_file() and (map_dir / "model.safetensors").is_file(),
    }
    ok = (
        all(mods[k]["ok"] for k in ("torch", "triton", "flex_gemm", "cumesh", "o_voxel", "natten", "pixal3d", "mapanything"))
        and gpu["cuda_available"]
    )
    return {
        "ok": ok,
        "command": "smoke",
        "cache_dir": str(args.cache_dir),
        "modules": mods,
        "gpu": gpu,
        "weights": weights,
    }


def _cmd_estimate_cameras(args: argparse.Namespace) -> dict[str, Any]:
    """Estimate multi-view camera poses, intrinsics and metric depth maps using MapAnything (Apache 2.0)."""
    _configure_cache_env(args.cache_dir)
    import numpy as np
    from PIL import Image, ImageOps
    import torch
    from mapanything.models import MapAnything
    from mapanything.utils.geometry import depthmap_to_world_frame
    from mapanything.utils.image import load_images

    t0 = time.perf_counter()
    image_paths = [Path(p).resolve() for p in args.images]
    for p in image_paths:
        if not p.is_file():
            raise FileNotFoundError(f"Requested view image is missing: {p}")

    view_ids = list(args.view_ids) if args.view_ids else [p.stem for p in image_paths]
    if len(view_ids) != len(image_paths):
        raise ValueError("--view-ids count must match --images count.")

    alpha_mask_paths = [Path(p).resolve() for p in args.alpha_masks] if args.alpha_masks else []
    if alpha_mask_paths and len(alpha_mask_paths) != len(image_paths):
        raise ValueError("--alpha-masks count must match --images count.")

    weights_dir = Path(args.weights_dir).resolve()
    if not (weights_dir / "model.safetensors").is_file():
        raise FileNotFoundError(f"MapAnything Apache weights missing in {weights_dir}")

    out_dir = Path(args.out_dir).resolve()
    depths_dir = out_dir / "depths"
    depths_dir.mkdir(parents=True, exist_ok=True)

    device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
    if device.type == "cuda":
        torch.cuda.set_device(device)
        torch.cuda.init()
        torch.cuda.reset_peak_memory_stats(device)

    orig_sizes: list[tuple[int, int]] = []
    views_read: list[dict[str, Any]] = []
    for vid, p in zip(view_ids, image_paths):
        with Image.open(p) as im:
            im = ImageOps.exif_transpose(im)
            orig_sizes.append(im.size)  # (W, H)
        views_read.append({"id": vid, "path": str(p), "sha256": _sha256(p), "size": list(orig_sizes[-1])})

    t_load = time.perf_counter()
    model = MapAnything.from_pretrained(str(weights_dir), local_files_only=True).to(device)
    model.eval()
    load_s = time.perf_counter() - t_load

    ma_views = load_images(
        [str(p) for p in image_paths],
        resize_mode="fixed_mapping",
        resolution_set=int(args.resolution_set),
    )

    t_inf = time.perf_counter()
    with torch.no_grad():
        outputs = model.infer(
            ma_views,
            memory_efficient_inference=True,
            minibatch_size=1,
            use_amp=(device.type == "cuda"),
            amp_dtype="bf16",
            apply_mask=True,
            mask_edges=True,
        )
    infer_s = time.perf_counter() - t_inf

    # Convert OpenCV/RDF c2w (+X right, +Y down, +Z forward) -> Blender/NeRF c2w (+X right, +Y up, -Z forward).
    rdf_to_nerf = np.diag([1.0, -1.0, -1.0, 1.0])
    cam_entries: list[dict[str, Any]] = []
    fg_points: list[np.ndarray] = []

    for idx, (vid, p, (w_orig, h_orig), pred) in enumerate(zip(view_ids, image_paths, orig_sizes, outputs)):
        depth_t = pred["depth_z"][0].squeeze(-1)  # (H_p, W_p)
        intr_t = pred["intrinsics"][0]            # (3, 3)
        pose_t = pred["camera_poses"][0]          # (4, 4) OpenCV RDF c2w
        valid_mask_np = pred["mask"][0].squeeze(-1).detach().cpu().numpy().astype(bool)

        pts3d_t, depth_valid_t = depthmap_to_world_frame(depth_t, intr_t, pose_t)
        valid_mask_np = valid_mask_np & depth_valid_t.detach().cpu().numpy().astype(bool)
        pts3d_np = pts3d_t.detach().cpu().numpy().astype(np.float64)

        depth_np = depth_t.detach().cpu().numpy().astype(np.float32)
        h_p, w_p = depth_np.shape
        intr_np = intr_t.detach().cpu().numpy().astype(np.float64)
        pose_rdf = pose_t.detach().cpu().numpy().astype(np.float64)
        pose_nerf = pose_rdf @ rdf_to_nerf

        # Invert MapAnything's uniform scale + center-crop back to original image dimensions.
        inv_s = min(w_orig / float(w_p), h_orig / float(h_p))
        fx_orig = float(intr_np[0, 0] * inv_s)
        fy_orig = float(intr_np[1, 1] * inv_s)
        cx_orig = float(intr_np[0, 2] * inv_s + (w_orig - w_p * inv_s) * 0.5)
        cy_orig = float(intr_np[1, 2] * inv_s + (h_orig - h_p * inv_s) * 0.5)

        # Resize depth map to original image frame for Level 4 consistency check.
        depth_clean = np.where(valid_mask_np & np.isfinite(depth_np) & (depth_np > 0), depth_np, 0.0).astype(np.float32)
        depth_pil = Image.fromarray(depth_clean, mode="F").resize((w_orig, h_orig), Image.Resampling.BILINEAR)
        depth_orig = np.asarray(depth_pil, dtype=np.float32)
        depth_path = depths_dir / f"{vid}_depth.npy"
        np.save(depth_path, depth_orig)

        # Collect foreground 3D points (using alpha mask if supplied, else MapAnything mask).
        fg_mask = valid_mask_np
        if alpha_mask_paths:
            with Image.open(alpha_mask_paths[idx]) as am:
                a_small = np.asarray(
                    am.convert("RGBA").getchannel("A").resize((w_p, h_p), Image.Resampling.BILINEAR),
                    dtype=np.uint8,
                )
            fg_mask = fg_mask & (a_small >= 128)
        else:
            with Image.open(p) as im:
                if im.mode == "RGBA":
                    a_raw = np.asarray(im.getchannel("A"), dtype=np.uint8)
                    if not np.all(a_raw == 255):
                        a_small = np.asarray(
                            im.getchannel("A").resize((w_p, h_p), Image.Resampling.BILINEAR),
                            dtype=np.uint8,
                        )
                        fg_mask = fg_mask & (a_small >= 128)
        if np.any(fg_mask):
            pts_sel = pts3d_np[fg_mask]
            step = max(1, len(pts_sel) // 4000)
            fg_points.append(pts_sel[::step])

        cam_entries.append({
            "id": vid,
            "width": int(w_orig),
            "height": int(h_orig),
            "intrinsics": {
                "fx": fx_orig,
                "fy": fy_orig,
                "cx": cx_orig,
                "cy": cy_orig,
                "distortion": [0.0, 0.0, 0.0, 0.0, 0.0],
            },
            "camera_to_world": pose_nerf.tolist(),
            "camera_to_world_rdf": pose_rdf.tolist(),
            "near": 0.01,
            "far": 100.0,
            "split": "used",
            "pose_source": "mapanything",
            "focal_source": "mapanything",
            "crop_box": None,
            "image_path": str(p),
            "depth_path": str(depth_path),
            "hfov_deg": round(math.degrees(2.0 * math.atan(w_orig / max(2.0 * fx_orig, 1e-6))), 3),
        })

    if fg_points:
        all_pts = np.concatenate(fg_points, axis=0)
        q_lo = np.percentile(all_pts, 2.0, axis=0)
        q_hi = np.percentile(all_pts, 98.0, axis=0)
        subj_center = (0.5 * (q_lo + q_hi)).tolist()
        subj_extents = np.maximum(q_hi - q_lo, 1e-4).tolist()
    else:
        subj_center = [0.0, 0.0, 0.0]
        subj_extents = [1.0, 1.0, 1.0]

    peak_vram_mib = (
        round(torch.cuda.max_memory_allocated(device) / (1024 * 1024), 1)
        if device.type == "cuda"
        else 0.0
    )
    peak_reserved_mib = (
        round(torch.cuda.max_memory_reserved(device) / (1024 * 1024), 1)
        if device.type == "cuda"
        else 0.0
    )

    manifest = {
        "schema_version": 1,
        "case_id": args.case_id or "mapanything_estimated",
        "visibility_scope": "private",
        "camera_convention": "blender_nerf",
        "world_up_transform": np.eye(4, dtype=np.float64).tolist(),
        "subject_center": subj_center,
        "subject_extents": subj_extents,
        "views": cam_entries,
    }
    manifest_path = out_dir / "cameras_estimated.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    return {
        "ok": True,
        "command": "estimate-cameras",
        "manifest": str(manifest_path),
        "depths_dir": str(depths_dir),
        "subject_center": subj_center,
        "subject_extents": subj_extents,
        "views_read": views_read,
        "estimator": {
            "model": "facebook/map-anything-apache",
            "license": "Apache-2.0",
            "weights_dir": str(weights_dir),
            "resolution_set": int(args.resolution_set),
            "amp_dtype": "bf16" if device.type == "cuda" else "fp32",
        },
        "metrics": {
            "load_s": round(load_s, 2),
            "infer_s": round(infer_s, 2),
            "total_s": round(time.perf_counter() - t0, 2),
            "peak_vram_allocated_mib": peak_vram_mib,
            "peak_vram_reserved_mib": peak_reserved_mib,
        },
    }


def _build_shape_only_pipeline(
    weights_dir: Path,
    dinov3_dir: Path,
    device: str,
    low_vram: bool,
):
    """Build a Pixal3D MV shape-only pipeline with confidence-weighted multi-view fusion."""
    import torch
    from pixal3d import models as pix_models
    from pixal3d.modules.sparse import SparseTensor
    from pixal3d.pipelines import samplers
    from pixal3d.pipelines.pixal3d_mv_image_to_3d import Pixal3DMVImageTo3DPipeline
    from pixal3d.trainers.flow_matching.mixins.image_conditioned_proj import (
        DinoV3ProjMultiViewFeatureExtractor,
        compute_relative_calc_mat,
        project_points_to_image_batch,
        sample_features,
    )

    class WeightedDinoV3ProjMVExtractor(DinoV3ProjMultiViewFeatureExtractor):
        """Extends Pixal3D MV feature extractor with per-pixel confidence-weighted fusion and sparse-coord projection."""

        def _project_points_single_view(
            self,
            pts_3d: torch.Tensor,
            z_patchtokens_spatial: torch.Tensor,
            image_for_naf: torch.Tensor | None,
            camera_angle_x_v: torch.Tensor,
            distance_v: torch.Tensor,
            mesh_scale_v: torch.Tensor,
            calc_mat_v: torch.Tensor,
            conf_v: torch.Tensor | None = None,
        ) -> tuple[torch.Tensor, torch.Tensor | None]:
            """Project explicit 3D points [B, K, 3] (sparse or dense) into one view without materializing R^3."""
            pts_scaled = pts_3d / mesh_scale_v.unsqueeze(-1).unsqueeze(-1) / 2.0
            img_pts, _, _ = project_points_to_image_batch(
                pts_scaled, calc_mat_v, camera_angle_x_v, self.proj_grid.image_resolution
            )
            img_pts_norm = (img_pts + 0.5) / self.proj_grid.image_resolution * 2.0 - 1.0

            lr_fmap = z_patchtokens_spatial.permute(0, 3, 1, 2)
            z_lr = sample_features(lr_fmap, img_pts_norm).permute(0, 2, 1)  # [B, K, D]
            if self.use_naf_upsample:
                self._load_naf()
                hr_fmap = self.naf_model(image_for_naf, lr_fmap, self.naf_target_size)
                z_hr = sample_features(hr_fmap, img_pts_norm).permute(0, 2, 1)  # [B, K, D]
                z_view = torch.cat([z_lr, z_hr], dim=-1)
                del hr_fmap, z_lr, z_hr
            else:
                z_view = z_lr

            w_v = None
            if conf_v is not None:
                w_v = sample_features(conf_v.to(dtype=z_view.dtype), img_pts_norm).permute(0, 2, 1)
                w_v = w_v.clamp(min=1e-4, max=1.0)
            return z_view, w_v

        def forward(
            self,
            image: torch.Tensor,
            camera_angle_x: torch.Tensor | None = None,
            distance: torch.Tensor | None = None,
            mesh_scale: torch.Tensor | None = None,
            transform_matrix: torch.Tensor | None = None,
            confidence_mask: torch.Tensor | None = None,
            sparse_coords: torch.Tensor | None = None,
            grid_resolution_override: int | None = None,
        ):
            if confidence_mask is None and sparse_coords is None:
                return super().forward(
                    image,
                    camera_angle_x=camera_angle_x,
                    distance=distance,
                    mesh_scale=mesh_scale,
                    transform_matrix=transform_matrix,
                )

            assert image.ndim == 5, f"Expected image [B,V,3,H,W], got {tuple(image.shape)}"
            B, V = image.shape[:2]
            calc_mat = compute_relative_calc_mat(
                transform_matrix, distance, self.proj_grid.front_view_transform_matrix
            )
            img_flat = image.reshape(B * V, *image.shape[2:])
            image_for_naf = img_flat.clone() if self.use_naf_upsample else None
            img_norm = self.transform(img_flat)

            # Build the exact 3D query points: either sparse active coords [B, N, 3] (45x less VRAM at R=96!)
            # or the full dense R^3 grid points [B, R^3, 3].
            if sparse_coords is not None:
                assert B == 1, "Sparse-coord projection supports batch size B=1."
                grid_res = int(grid_resolution_override or self.grid_resolution)
                one_dim = torch.linspace(-1.0, 1.0, grid_res, device=image.device, dtype=torch.float32)
                gx = one_dim[sparse_coords[:, 1].long()]
                gy = one_dim[sparse_coords[:, 2].long()]
                gz = one_dim[sparse_coords[:, 3].long()]
                # Identical to ProjGrid.__init__: rotation_matrix @ [x, y, z] = [x, -z, y]
                query_pts = torch.stack((gx, -gz, gy), dim=-1).unsqueeze(0)  # [1, N, 3]
            else:
                query_pts = self.proj_grid.grid_points.to(image.device).unsqueeze(0).expand(B, -1, -1)

            with torch.no_grad():
                z = self.extract_features(img_norm)
                z_clstoken = z[:, 0:1]
                num_reg = getattr(self.model.config, "num_register_tokens", 4)
                z_regtokens = z[:, 1 : 1 + num_reg]
                z_patchtokens = z[:, 1 + num_reg :]
                z_patchtokens_spatial = z_patchtokens.reshape(
                    B * V, self.patch_number, self.patch_number, -1
                )

                camera_angle_x_flat = camera_angle_x.reshape(B * V)
                distance_flat = distance.reshape(B * V)
                mesh_scale_flat = mesh_scale[:, None].expand(B, V).reshape(B * V)
                calc_mat_flat = calc_mat.reshape(B * V, 4, 4)

                z_proj_acc = None
                w_sum = None
                for v in range(V):
                    idx = torch.arange(v, B * V, V, device=z.device)
                    img_naf_v = image_for_naf[idx] if self.use_naf_upsample else None
                    conf_v = confidence_mask[:, v].to(device=z.device) if confidence_mask is not None else None
                    z_view, w_v = self._project_points_single_view(
                        query_pts,
                        z_patchtokens_spatial[idx],
                        img_naf_v,
                        camera_angle_x_flat[idx],
                        distance_flat[idx],
                        mesh_scale_flat[idx],
                        calc_mat_flat[idx],
                        conf_v=conf_v,
                    )
                    if w_v is not None:
                        z_view.mul_(w_v)
                        if z_proj_acc is None:
                            z_proj_acc = z_view.contiguous()
                            w_sum = w_v.contiguous()
                        else:
                            z_proj_acc.add_(z_view)
                            w_sum.add_(w_v)
                            del z_view
                        del w_v
                    else:
                        if z_proj_acc is None:
                            z_proj_acc = z_view.contiguous()
                        else:
                            z_proj_acc.add_(z_view)
                            del z_view

                if w_sum is not None:
                    z_proj = z_proj_acc.div_(w_sum)
                else:
                    z_proj = z_proj_acc.div_(float(V))

                z_global_all = torch.cat([z_clstoken, z_regtokens], dim=1)
                z_global_all = z_global_all.reshape(B, V, z_global_all.shape[-2], z_global_all.shape[-1])
                if confidence_mask is not None:
                    view_w = confidence_mask[:, :, 0].mean(dim=(-2, -1)).to(device=z.device, dtype=z_global_all.dtype)
                    view_w = view_w.clamp(min=1e-4)
                    view_w = (view_w / view_w.sum(dim=1, keepdim=True)).unsqueeze(-1).unsqueeze(-1)
                    z_global = (z_global_all * view_w).sum(dim=1)
                else:
                    z_global = z_global_all.mean(dim=1)

            return z_global, z_proj

    class Pixal3DMVShapeOnlyPipeline(Pixal3DMVImageTo3DPipeline):
        model_names_to_load = [
            "sparse_structure_flow_model",
            "sparse_structure_decoder",
            "shape_slat_flow_model_512",
            "shape_slat_flow_model_1024",
            "shape_slat_decoder",
        ]

        def _run_extractor(
            self,
            image_cond_model,
            views: dict,
            camera_angle_x,
            distance,
            mesh_scale,
            *,
            sparse_coords: torch.Tensor | None = None,
            grid_resolution_override: int | None = None,
        ):
            dev = self.device
            image = self._image_for(views, image_cond_model).to(dev)
            cam_angle = torch.as_tensor(camera_angle_x, dtype=torch.float32, device=dev)
            dist = torch.as_tensor(distance, dtype=torch.float32, device=dev)
            transform_matrix = views["transform_matrix"].to(dev)
            scale = torch.as_tensor(mesh_scale, dtype=torch.float32, device=dev).reshape(-1)
            conf_dict = views.get("confidence_masks")
            conf = conf_dict.get(image_cond_model.image_size) if conf_dict else None
            if conf is not None:
                conf = conf.to(dev)
            return image_cond_model(
                image,
                camera_angle_x=cam_angle,
                distance=dist,
                mesh_scale=scale,
                transform_matrix=transform_matrix,
                confidence_mask=conf,
                sparse_coords=sparse_coords,
                grid_resolution_override=grid_resolution_override,
            )

        @torch.no_grad()
        def get_proj_cond_shape(
            self,
            image_cond_model,
            image,
            coords: torch.Tensor,
            camera_angle_x=None,
            distance=None,
            mesh_scale=1.0,
            grid_resolution_override: int | None = None,
        ) -> dict:
            """Sparse-coordinate projection: evaluates ONLY active coords (cuts R=96 VRAM from ~7.2 GB to ~160 MB)."""
            views = self._views_of(image)
            dev = self.device
            if self.low_vram:
                image_cond_model.to(dev)
            z_global, z_proj = self._run_extractor(
                image_cond_model,
                views,
                camera_angle_x,
                distance,
                mesh_scale,
                sparse_coords=coords.to(dev),
                grid_resolution_override=grid_resolution_override,
            )
            z_proj_sparse = z_proj[0]  # [N, C]
            z_proj_st = SparseTensor(feats=z_proj_sparse, coords=coords.to(dev))
            if self.low_vram:
                image_cond_model.cpu()
            return {
                "cond": {"global": z_global, "proj": z_proj_st},
                "neg_cond": {
                    "global": torch.zeros_like(z_global),
                    "proj": SparseTensor(feats=torch.zeros_like(z_proj_sparse), coords=coords.to(dev)),
                },
            }

        @torch.no_grad()
        def _carve_stage1_coords(
            self,
            coords: torch.Tensor,
            views: dict,
            ss_res: int = 32,
            dilate_px: int = 12,
        ) -> tuple[torch.Tensor, dict[str, Any]]:
            """Conservative confidence-aware visual-hull carve on Stage-1 sparse voxels.

            Removes provably empty hallucinated floor sheets / floating appendages that project
            strictly outside dilated foreground alpha masks in reliable views, before Stage 2/3 run.
            """
            alphas = views.get("alphas_512")  # [1, V, 1, 512, 512]
            if alphas is None or alphas.shape[1] < 2 or coords.shape[0] == 0:
                return coords, {"applied": False, "before": int(coords.shape[0]), "after": int(coords.shape[0])}

            dev = coords.device
            V = alphas.shape[1]
            c2w = views["transform_matrix"].to(dev)
            fov = views["camera_angle_x"].to(dev)
            dist = views["camera_distance"].to(dev)
            mesh_scale = float(views["mesh_scale"])
            calc_mat = compute_relative_calc_mat(
                c2w, dist, self.image_cond_model_ss.proj_grid.front_view_transform_matrix
            )

            one_dim = torch.linspace(-1.0, 1.0, ss_res, device=dev, dtype=torch.float32)
            gx = one_dim[coords[:, 1].long()]
            gy = one_dim[coords[:, 2].long()]
            gz = one_dim[coords[:, 3].long()]
            pts = torch.stack((gx, -gz, gy), dim=-1).unsqueeze(0) / (2.0 * mesh_scale)  # [1, N, 3]

            # Dilate binary foreground alpha with max_pool2d so thin details near silhouette are never clipped.
            k = 2 * int(dilate_px) + 1
            a_bin = (alphas[0].to(dev) > 0.05).float()  # [V, 1, 512, 512]
            a_dil = torch.nn.functional.max_pool2d(a_bin, kernel_size=k, stride=1, padding=int(dilate_px)) > 0.5

            conf_dict = views.get("confidence_masks")
            conf_512 = conf_dict[512][0].to(dev) if (conf_dict and 512 in conf_dict) else None

            keep = torch.ones(coords.shape[0], dtype=torch.bool, device=dev)
            for v in range(V):
                uv, _, valid = project_points_to_image_batch(
                    pts, calc_mat[:, v], fov[:, v], resolution=512
                )
                px = uv[0, :, 0].round().long().clamp(0, 511)
                py = uv[0, :, 1].round().long().clamp(0, 511)
                in_fg = a_dil[v, 0, py, px]
                reliable = (conf_512[v, 0, py, px] >= 0.5) if conf_512 is not None else torch.ones_like(in_fg)
                veto = valid[0] & reliable & (~in_fg)
                keep &= ~veto

            before = int(coords.shape[0])
            after = int(keep.sum().item())
            # Fail-safe: never carve away >85% of Stage-1 voxels (protects against miscalibrated rigs).
            if after < max(16, int(before * 0.15)):
                return coords, {
                    "applied": False,
                    "reason": "carve_exceeded_85pct_safety_cap",
                    "before": before,
                    "would_keep": after,
                }
            return coords[keep], {
                "applied": True,
                "before": before,
                "after": after,
                "carved": before - after,
                "dilate_px": int(dilate_px),
            }

        @torch.no_grad()
        def run_mv_shape_only(
            self,
            views: dict,
            *,
            seed: int = 42,
            resolution: int = 1024,
            max_num_tokens: int = 49152,
            ss_sampler_params: dict | None = None,
            shape_sampler_params: dict | None = None,
            vh_carve: bool = True,
        ):
            if resolution not in (1024, 1536):
                raise ValueError(f"Pixal3D MV cascade supports resolution 1024 or 1536, got {resolution}")
            ss_params = dict(ss_sampler_params or {})
            shape_params = dict(shape_sampler_params or {})
            torch.manual_seed(seed)
            if torch.cuda.is_available():
                torch.cuda.manual_seed_all(seed)

            stage_timings: dict[str, float] = {}
            stage_vram_mib: dict[str, float] = {}

            def _mark_vram(stage: str) -> None:
                if torch.cuda.is_available():
                    torch.cuda.synchronize()
                    stage_vram_mib[stage] = round(torch.cuda.max_memory_allocated(self.device) / (1024 * 1024), 1)

            cam_angle = views["camera_angle_x"]
            dist = views["camera_distance"]
            mesh_scale = views["mesh_scale"]

            # Stage 1: Sparse structure (+ optional conservative confidence-aware visual-hull carve)
            t_s = time.perf_counter()
            cond_ss = self.get_proj_cond_ss([views], camera_angle_x=cam_angle, distance=dist, mesh_scale=mesh_scale)
            coords = self.sample_sparse_structure(cond_ss, 32, 1, ss_params)
            del cond_ss
            if vh_carve:
                coords, vh_carve_info = self._carve_stage1_coords(coords, views, ss_res=32)
            else:
                vh_carve_info = {"applied": False, "before": int(coords.shape[0]), "after": int(coords.shape[0])}
            torch.cuda.empty_cache()
            stage_timings["stage1_ss_s"] = round(time.perf_counter() - t_s, 2)
            _mark_vram("stage1_ss")

            # Stage 2: Shape LR 512
            t_s = time.perf_counter()
            cond_lr = self.get_proj_cond_shape(
                self.image_cond_model_shape_512, [views], coords,
                camera_angle_x=cam_angle, distance=dist, mesh_scale=mesh_scale,
            )
            lr_slat = self.sample_shape_slat(
                cond_lr, self.models["shape_slat_flow_model_512"], coords, shape_params
            )
            del cond_lr
            torch.cuda.empty_cache()
            stage_timings["stage2_shape512_s"] = round(time.perf_counter() - t_s, 2)
            _mark_vram("stage2_shape512")

            # Stage 3a: Upsample LR -> HR coordinates
            t_s = time.perf_counter()
            if self.low_vram:
                self.models["shape_slat_decoder"].to(self.device)
                self.models["shape_slat_decoder"].low_vram = True
            hr_coords = self.models["shape_slat_decoder"].upsample(lr_slat, upsample_times=4)
            if self.low_vram:
                self.models["shape_slat_decoder"].cpu()
                self.models["shape_slat_decoder"].low_vram = False

            lr_resolution = 512
            actual_hr_resolution = int(resolution)
            while True:
                grid_res = actual_hr_resolution // 16
                quant_coords = torch.cat([
                    hr_coords[:, :1],
                    ((hr_coords[:, 1:] + 0.5) / lr_resolution * (grid_res - 1)).round().int(),
                ], dim=1)
                hr_coords_unique = quant_coords.unique(dim=0)
                num_tokens = int(hr_coords_unique.shape[0])
                if num_tokens < max_num_tokens or actual_hr_resolution == 1024:
                    break
                actual_hr_resolution -= 128

            actual_grid_res = actual_hr_resolution // 16
            del lr_slat, hr_coords, quant_coords
            torch.cuda.empty_cache()
            stage_timings["stage3a_upsample_s"] = round(time.perf_counter() - t_s, 2)
            _mark_vram("stage3a_upsample")

            # Stage 3b: Shape HR
            t_s = time.perf_counter()
            cond_hr = self.get_proj_cond_shape(
                self.image_cond_model_shape_1024, [views], hr_coords_unique,
                camera_angle_x=cam_angle, distance=dist, mesh_scale=mesh_scale,
                grid_resolution_override=actual_grid_res,
            )
            flow_hr = self.models["shape_slat_flow_model_1024"]
            noise_hr = SparseTensor(
                feats=torch.randn(hr_coords_unique.shape[0], flow_hr.in_channels, device=self.device),
                coords=hr_coords_unique,
            )
            sampler_params_hr = {**self.shape_slat_sampler_params, **shape_params}
            if self.low_vram:
                flow_hr.to(self.device)
            hr_slat = self.shape_slat_sampler.sample(
                flow_hr, noise_hr, **cond_hr, **sampler_params_hr,
                verbose=True, tqdm_desc=f"Sampling HR shape SLat (proj, {actual_hr_resolution})",
            ).samples
            if self.low_vram:
                flow_hr.cpu()
            std = torch.tensor(self.shape_slat_normalization["std"], device=hr_slat.device)[None]
            mean = torch.tensor(self.shape_slat_normalization["mean"], device=hr_slat.device)[None]
            shape_slat = hr_slat * std + mean
            del cond_hr, noise_hr, hr_slat, hr_coords_unique
            torch.cuda.empty_cache()
            stage_timings["stage3b_shape_hr_s"] = round(time.perf_counter() - t_s, 2)
            _mark_vram("stage3b_shape_hr")

            # Stage 4: Decode shape only (skip texture flow & texture decoder)
            t_s = time.perf_counter()
            meshes, _ = self.decode_shape_slat(shape_slat, actual_hr_resolution)
            torch.cuda.synchronize()
            mesh = meshes[0]
            mesh.fill_holes()
            del shape_slat, meshes
            torch.cuda.empty_cache()
            stage_timings["stage4_decode_s"] = round(time.perf_counter() - t_s, 2)
            _mark_vram("stage4_decode")

            return mesh, {
                "requested_resolution": int(resolution),
                "actual_hr_resolution": int(actual_hr_resolution),
                "num_hr_tokens": int(num_tokens),
                "vh_carve": vh_carve_info,
                "stage_timings_s": stage_timings,
                "stage_peak_vram_mib": stage_vram_mib,
            }

    cfg_path = weights_dir / "pipeline_mv.json"
    if not cfg_path.is_file():
        raise FileNotFoundError(f"Missing {cfg_path}")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))["args"]

    loaded_models: dict[str, Any] = {}
    for k in Pixal3DMVShapeOnlyPipeline.model_names_to_load:
        rel = cfg["models"][k]
        ckpt_base = str((weights_dir / rel).resolve())
        loaded_models[k] = pix_models.from_pretrained(ckpt_base)

    pipeline = Pixal3DMVShapeOnlyPipeline(loaded_models)
    pipeline.sparse_structure_sampler = getattr(samplers, cfg["sparse_structure_sampler"]["name"])(
        **cfg["sparse_structure_sampler"]["args"]
    )
    pipeline.sparse_structure_sampler_params = cfg["sparse_structure_sampler"]["params"]
    pipeline.shape_slat_sampler = getattr(samplers, cfg["shape_slat_sampler"]["name"])(
        **cfg["shape_slat_sampler"]["args"]
    )
    pipeline.shape_slat_sampler_params = cfg["shape_slat_sampler"]["params"]
    pipeline.shape_slat_normalization = cfg["shape_slat_normalization"]
    pipeline.rembg_model = None
    pipeline.default_pipeline_type = "1024_cascade"

    dinov3_local = str(dinov3_dir.resolve())
    pipeline.image_cond_model_ss = WeightedDinoV3ProjMVExtractor(
        model_name=dinov3_local, image_size=512, grid_resolution=16, multiview_fusion="average",
    ).eval()
    pipeline.image_cond_model_shape_512 = WeightedDinoV3ProjMVExtractor(
        model_name=dinov3_local, image_size=512, grid_resolution=32,
        use_naf_upsample=True, naf_target_size=512, multiview_fusion="average",
    ).eval()
    pipeline.image_cond_model_shape_1024 = WeightedDinoV3ProjMVExtractor(
        model_name=dinov3_local, image_size=1024, grid_resolution=64,
        use_naf_upsample=True, naf_target_size=512, multiview_fusion="average",
    ).eval()
    pipeline.image_cond_model_tex_1024 = None

    cond_attrs = ("image_cond_model_ss", "image_cond_model_shape_512", "image_cond_model_shape_1024")
    if low_vram:
        for attr in cond_attrs:
            m = getattr(pipeline, attr)
            if getattr(m, "use_naf_upsample", False):
                m._load_naf()
        pipeline._device = torch.device(device)
        pipeline.low_vram = True
    else:
        pipeline.low_vram = False
        pipeline._device = torch.device(device)
        pipeline.cuda()
        for attr in cond_attrs:
            m = getattr(pipeline, attr)
            m.cuda()
            if getattr(m, "use_naf_upsample", False):
                m._load_naf()
    return pipeline


def _load_mv_bundle(transforms_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    """Load and strictly validate transforms.json + RGBA square views (+ optional confidence masks)."""
    import numpy as np
    from PIL import Image
    import torch

    base_dir = transforms_path.parent
    meta = json.loads(transforms_path.read_text(encoding="utf-8-sig"))
    frames = meta.get("frames") or []
    if not frames:
        raise ValueError(f"No frames listed in {transforms_path}")

    def _fov_of(frame: dict[str, Any]) -> float:
        for src in (frame, meta):
            if "camera_angle_x" in src:
                return float(src["camera_angle_x"])
        raise KeyError(f"'camera_angle_x' missing for frame {frame.get('file_path')}")

    rgba_list: list[Image.Image] = []
    conf_list: list[Image.Image | None] = []
    views_read: list[dict[str, Any]] = []
    has_any_conf = False

    for fr in frames:
        img_path = (base_dir / fr["file_path"]).resolve()
        if not img_path.is_file():
            raise FileNotFoundError(f"Missing view file listed in transforms.json: {img_path}")
        im = Image.open(img_path).convert("RGBA")
        if im.width != im.height:
            raise ValueError(f"Pixal3D MV requires square views (pad_to_square_camera); got {im.size} for {img_path.name}")
        alpha = np.asarray(im.getchannel("A"), dtype=np.uint8)
        if not np.any(alpha > 0):
            raise ValueError(f"View {img_path.name} has an empty alpha mask.")
        rgba_list.append(im)

        conf_mean = 1.0
        conf_im: Image.Image | None = None
        if fr.get("confidence_mask_path"):
            cp = (base_dir / fr["confidence_mask_path"]).resolve()
            if not cp.is_file():
                raise FileNotFoundError(f"Missing confidence mask listed in transforms.json: {cp}")
            conf_im = Image.open(cp).convert("L")
            conf_mean = float(np.asarray(conf_im, dtype=np.float32).mean() / 255.0)
            has_any_conf = True
        conf_list.append(conf_im)
        views_read.append({
            "name": fr.get("name", img_path.stem),
            "path": str(img_path),
            "sha256": _sha256(img_path),
            "size": [im.width, im.height],
            "confidence_mean": round(conf_mean, 4),
        })

    def _to_cond_tensor(im: Image.Image, size: int) -> torch.Tensor:
        rs = im.resize((size, size), Image.Resampling.LANCZOS)
        a = torch.from_numpy(np.asarray(rs.getchannel("A"), dtype=np.float32) / 255.0)
        rgb = torch.from_numpy(np.asarray(rs.convert("RGB"), dtype=np.float32) / 255.0).permute(2, 0, 1)
        return rgb * a.unsqueeze(0)

    def _to_conf_tensor(cim: Image.Image | None, size: int) -> torch.Tensor:
        if cim is None:
            return torch.ones((1, size, size), dtype=torch.float32)
        rs = cim.resize((size, size), Image.Resampling.BILINEAR)
        arr = np.asarray(rs, dtype=np.float32) / 255.0
        return torch.from_numpy(arr).unsqueeze(0)

    def _to_alpha_tensor(im: Image.Image, size: int) -> torch.Tensor:
        rs = im.resize((size, size), Image.Resampling.BILINEAR)
        return torch.from_numpy(np.asarray(rs.getchannel("A"), dtype=np.float32) / 255.0).unsqueeze(0)

    images = {
        sz: torch.stack([_to_cond_tensor(im, sz) for im in rgba_list], dim=0).unsqueeze(0)
        for sz in (512, 1024)
    }
    alphas_512 = torch.stack([_to_alpha_tensor(im, 512) for im in rgba_list], dim=0).unsqueeze(0)
    confidence_masks = (
        {
            sz: torch.stack([_to_conf_tensor(cim, sz) for cim in conf_list], dim=0).unsqueeze(0)
            for sz in (512, 1024)
        }
        if has_any_conf
        else None
    )

    c2w = torch.tensor([fr["transform_matrix"] for fr in frames], dtype=torch.float32).unsqueeze(0)
    fov = torch.tensor([_fov_of(fr) for fr in frames], dtype=torch.float32).unsqueeze(0)
    dist = torch.norm(c2w[:, :, :3, 3], dim=-1)
    mesh_scale = float(meta.get("mesh_scale", 1.0))

    bundle = {
        "images": images,
        "alphas_512": alphas_512,
        "confidence_masks": confidence_masks,
        "camera_angle_x": fov,
        "camera_distance": dist,
        "transform_matrix": c2w,
        "mesh_scale": mesh_scale,
        "view_names": [v["name"] for v in views_read],
    }
    return bundle, views_read, meta


def _remesh_and_export_glb(
    raw_mesh,
    out_glb: Path,
    *,
    grid_res: int,
    remesh_band: float,
    decimation_target: int,
    mesh_scale: float,
    world_up_transform: list[list[float]] | None,
    apply_world_up: bool,
    out_world_stl: Path | None = None,
) -> dict[str, Any]:
    """GPU narrow-band Dual Contouring remesh + QEM simplify + strict 2-manifold pinch cleanup -> GLB."""
    import cumesh
    import manifold3d as md
    import numpy as np
    import torch
    import trimesh

    t0 = time.perf_counter()
    vertices = raw_mesh.vertices.cuda().contiguous()
    faces = raw_mesh.faces.cuda().contiguous()

    cm = cumesh.CuMesh()
    cm.init(vertices, faces)
    cm.fill_holes(max_hole_perimeter=3e-2)
    vertices, faces = cm.read()
    bvh = cumesh.cuBVH(vertices, faces)

    center = torch.zeros(3, dtype=torch.float32, device=vertices.device)
    scale = (float(grid_res) + 3.0 * float(remesh_band)) / float(grid_res)
    rem_v, rem_f = cumesh.remeshing.remesh_narrow_band_dc(
        vertices, faces,
        center=center,
        scale=scale,
        resolution=int(grid_res),
        band=float(remesh_band),
        project_back=0.0,
        verbose=False,
        bvh=bvh,
    )
    cm.init(rem_v, rem_f)
    remeshed_faces = int(cm.num_faces)
    if decimation_target > 0 and cm.num_faces > decimation_target:
        cm.simplify(int(decimation_target), verbose=False)
    cm.unify_face_orientations()
    out_v, out_f = cm.read()
    verts = out_v.detach().cpu().numpy().astype(np.float32)
    tris = out_f.detach().cpu().numpy().astype(np.int32)
    del cm, bvh, vertices, faces, rem_v, rem_f, out_v, out_f
    torch.cuda.empty_cache()

    # Strict 2-manifold pinch-edge resolution + negative micro-bubble removal (matches trellis.post_to_glb).
    solid = md.Manifold(md.Mesh(
        vert_properties=np.ascontiguousarray(verts, dtype=np.float32),
        tri_verts=np.ascontiguousarray(tris, dtype=np.uint32),
    ))
    manifold_ok = solid.status() == md.Error.NoError and not solid.is_empty()
    if manifold_ok:
        raw = solid.to_mesh()
        v = np.array(raw.vert_properties[:, :3], dtype=np.float64)
        f = np.array(raw.tri_verts, dtype=np.int64)
        clean = trimesh.Trimesh(v, f, process=False)
        if len(v) > 0:
            max_ext = float(np.max(v.max(axis=0) - v.min(axis=0)))
            if max_ext > 0:
                quant = np.round(v / max_ext, 5)
                _, inv, counts = np.unique(quant, axis=0, return_inverse=True, return_counts=True)
                dup = counts[inv] > 1
                if np.any(dup):
                    v[dup] -= clean.vertex_normals[dup] * (max_ext * 5e-5)
                    clean = trimesh.Trimesh(v, f, process=False)
        shells = clean.split(only_watertight=False, repair=False)
        positive = [s for s in shells if s.is_watertight and s.volume > 0]
        if positive:
            max_vol = max(float(s.volume) for s in positive)
            kept = [s for s in positive if float(s.volume) >= max_vol * 1e-5 or len(s.faces) >= 200]
            clean = trimesh.util.concatenate(kept or [max(positive, key=lambda s: float(s.volume))])
        verts = np.asarray(clean.vertices, dtype=np.float64)
        tris = np.asarray(clean.faces, dtype=np.int64)
    else:
        verts = verts.astype(np.float64)
        tris = tris.astype(np.int64)

    # Pixal3D raw decoded coordinates are already glTF Y-up (+X right, +Y up, +Z front),
    # with p_canon_zup = R_x(+90°) @ (v / mesh_scale) matching transforms.json Blender Z-up space.
    if abs(mesh_scale - 1.0) > 1e-9:
        verts = verts / float(mesh_scale)

    # Canonical Blender Z-up coordinates: (x, -z, y)
    p_canon_zup = np.column_stack([verts[:, 0], -verts[:, 2], verts[:, 1]])
    wup = None
    if world_up_transform is not None:
        cand = np.asarray(world_up_transform, dtype=np.float64)
        if cand.shape == (4, 4) and np.isfinite(cand).all():
            wup = cand

    world_stl_written = None
    if out_world_stl is not None:
        if wup is not None:
            p_hom = np.column_stack([p_canon_zup, np.ones(len(p_canon_zup), dtype=np.float64)])
            p_world = (p_hom @ wup.T)[:, :3]
        else:
            p_world = p_canon_zup
        out_world_stl.parent.mkdir(parents=True, exist_ok=True)
        trimesh.Trimesh(vertices=p_world.astype(np.float32), faces=tris.astype(np.int32), process=False).export(
            out_world_stl, file_type="stl"
        )
        world_stl_written = str(out_world_stl)

    applied_wup = False
    if apply_world_up and wup is not None and not np.allclose(wup, np.eye(4), atol=1e-6):
        # Apply pure rotation part of world_up_transform to keep GLB in upright ~unit glTF meters.
        rot_part = wup[:3, :3]
        col_norms = np.linalg.norm(rot_part, axis=0)
        scale_est = float(np.mean(col_norms))
        if scale_est > 1e-9:
            rot_unit = rot_part / scale_est
            p_upright = p_canon_zup @ rot_unit.T
            # Blender Z-up -> glTF Y-up: (x, z, -y)
            verts = np.column_stack([p_upright[:, 0], p_upright[:, 2], -p_upright[:, 1]])
            applied_wup = True

    out_mesh = trimesh.Trimesh(vertices=verts.astype(np.float32), faces=tris.astype(np.int32), process=False)
    out_glb.parent.mkdir(parents=True, exist_ok=True)
    out_mesh.export(out_glb, file_type="glb")

    return {
        "remesh_s": round(time.perf_counter() - t0, 2),
        "remeshed_faces": remeshed_faces,
        "exported_vertices": int(len(out_mesh.vertices)),
        "exported_faces": int(len(out_mesh.faces)),
        "watertight": bool(out_mesh.is_watertight),
        "manifold_cleaned": bool(manifold_ok),
        "applied_world_up_transform": applied_wup,
        "world_stl": world_stl_written,
        "bounds_glb": out_mesh.bounds.tolist(),
    }


def _cmd_reconstruct(args: argparse.Namespace) -> dict[str, Any]:
    _configure_cache_env(args.cache_dir)
    import torch

    t0 = time.perf_counter()
    transforms_path = Path(args.transforms).resolve()
    out_glb = Path(args.output).resolve()
    weights_dir = Path(args.weights_dir).resolve()
    dinov3_dir = Path(args.dinov3_dir).resolve()

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU is required for Pixal3D MV reconstruction.")

    bundle, views_read, meta = _load_mv_bundle(transforms_path)
    device = torch.device("cuda:0")
    torch.cuda.set_device(device)
    torch.cuda.init()
    torch.cuda.reset_peak_memory_stats(device)

    t_load = time.perf_counter()
    pipeline = _build_shape_only_pipeline(
        weights_dir=weights_dir,
        dinov3_dir=dinov3_dir,
        device="cuda",
        low_vram=not args.no_low_vram,
    )
    load_s = time.perf_counter() - t_load

    ss_params = {
        "steps": int(args.ss_steps),
        "guidance_strength": float(args.ss_cfg),
        "guidance_rescale": float(args.ss_guidance_rescale),
        "rescale_t": float(args.ss_rescale_t),
    }
    shape_params = {
        "steps": int(args.shape_steps),
        "guidance_strength": float(args.shape_cfg),
        "guidance_rescale": float(args.shape_guidance_rescale),
        "rescale_t": float(args.shape_rescale_t),
    }

    mesh, run_info = pipeline.run_mv_shape_only(
        bundle,
        seed=int(args.seed),
        resolution=int(args.resolution),
        max_num_tokens=int(args.max_num_tokens),
        ss_sampler_params=ss_params,
        shape_sampler_params=shape_params,
        vh_carve=not args.no_vh_carve,
    )

    export_info = _remesh_and_export_glb(
        mesh,
        out_glb,
        grid_res=run_info["actual_hr_resolution"],
        remesh_band=float(args.remesh_band),
        decimation_target=int(args.decimation_target),
        mesh_scale=float(bundle["mesh_scale"]),
        world_up_transform=meta.get("world_up_transform"),
        apply_world_up=bool(args.apply_world_up),
        out_world_stl=Path(args.output_world_stl).resolve() if args.output_world_stl else None,
    )

    peak_alloc = round(torch.cuda.max_memory_allocated(device) / (1024 * 1024), 1)
    peak_res = round(torch.cuda.max_memory_reserved(device) / (1024 * 1024), 1)
    props = torch.cuda.get_device_properties(device)

    return {
        "ok": True,
        "command": "reconstruct",
        "output": str(out_glb),
        "transforms": str(transforms_path),
        "views_read": views_read,
        "confidence_weighted": bundle["confidence_masks"] is not None,
        "environment": {
            "gpu_name": props.name,
            "vram_total_mib": int(props.total_memory // (1024 * 1024)),
            "torch_version": torch.__version__,
            "cuda_version": torch.version.cuda,
            "attn_backend": os.environ.get("ATTN_BACKEND"),
            "sparse_attn_backend": os.environ.get("SPARSE_ATTN_BACKEND"),
            "low_vram": not args.no_low_vram,
            "pixal3d_git_rev": _git_rev(args.cache_dir / "src" / "Pixal3D"),
            "weights_dir": str(weights_dir),
            "dinov3_dir": str(dinov3_dir),
        },
        "params": {
            "seed": int(args.seed),
            "resolution": int(args.resolution),
            "max_num_tokens": int(args.max_num_tokens),
            "remesh_band": float(args.remesh_band),
            "decimation_target": int(args.decimation_target),
            "ss_sampler": ss_params,
            "shape_sampler": shape_params,
        },
        "metrics": {
            "load_s": round(load_s, 2),
            "total_s": round(time.perf_counter() - t0, 2),
            "peak_vram_allocated_mib": peak_alloc,
            "peak_vram_reserved_mib": peak_res,
            **run_info,
            **export_info,
        },
    }


def _cmd_fuse_p2(args: argparse.Namespace) -> dict[str, Any]:
    """Visibility-safe directional fusion of a single-view front P2 refiner (Direct3D-V3) with a P1 MV base mesh.

    1. Drops Direct3D Marching Cubes negative-volume internal pocket shells.
    2. Aligns refined mesh isotropically to the P1 canonical Y-up base bounding box.
    3. Keeps ALL front-visible surfaces 100% untouched (orthographic front z-buffer visibility gate)
       and blends strictly front-occluded rear-facing surfaces (-n_z > 0.35) smoothly back onto the
       multi-view P1 base via GPU cuBVH unsigned_distance.
    4. Runs GPU CuMesh QEM decimation + strict manifold3d pinch-edge cleanup so float32 STL round-trips
       remain strictly watertight.
    """
    import cumesh
    import manifold3d as md
    import numpy as np
    from scipy.ndimage import maximum_filter
    import torch
    import trimesh

    t0 = time.perf_counter()
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU is required for fuse-p2.")
    torch.cuda.set_device(0)
    torch.cuda.init()

    refined_path = Path(args.refined_glb).resolve()
    base_path = Path(args.base_glb).resolve()
    out_glb = Path(args.output).resolve()
    out_glb.parent.mkdir(parents=True, exist_ok=True)

    m_ref_raw = trimesh.load(refined_path, force="mesh")
    m_base = trimesh.load(base_path, force="mesh")

    # 1. Remove internal negative-volume pocket shells produced by sparse Marching Cubes.
    shells0 = m_ref_raw.split(only_watertight=False, repair=False)
    neg_shells_dropped = sum(1 for s in shells0 if float(s.volume) <= 0.0)
    outer_shells = [s for s in shells0 if float(s.volume) > 0.0]
    if outer_shells:
        max_v = max(float(s.volume) for s in outer_shells)
        m_ref = trimesh.util.concatenate([s for s in outer_shells if float(s.volume) >= max_v * 1e-4])
    else:
        m_ref = m_ref_raw

    # 2. Align m_ref isotropically to m_base bounding box (both canonical glTF Y-up: +X right, +Y up, +Z front).
    c_ref = 0.5 * (m_ref.bounds[0] + m_ref.bounds[1])
    c_base = 0.5 * (m_base.bounds[0] + m_base.bounds[1])
    s_ref = float(np.max(m_ref.bounds[1] - m_ref.bounds[0]))
    s_base = float(np.max(m_base.bounds[1] - m_base.bounds[0]))
    if s_ref <= 1e-9 or s_base <= 1e-9:
        raise ValueError("Degenerate bounding box in fuse-p2 inputs.")
    v_ref = (np.asarray(m_ref.vertices, dtype=np.float64) - c_ref) * (s_base / s_ref) + c_base
    f_ref = np.asarray(m_ref.faces, dtype=np.int64)

    rear_blended_frac = 0.0
    if not args.no_rear_blend:
        m_ref_al = trimesh.Trimesh(v_ref, f_ref, process=False)
        vn = np.asarray(m_ref_al.vertex_normals, dtype=np.float32)

        # Orthographic front z-buffer visibility gate (+Z is front): front-visible vertices stay strictly untouched.
        bmin, bmax = v_ref.min(axis=0), v_ref.max(axis=0)
        grid_r = 1024
        gx = np.clip(((v_ref[:, 0] - bmin[0]) / max(bmax[0] - bmin[0], 1e-6) * (grid_r - 1)).astype(np.int32), 0, grid_r - 1)
        gy = np.clip(((v_ref[:, 1] - bmin[1]) / max(bmax[1] - bmin[1], 1e-6) * (grid_r - 1)).astype(np.int32), 0, grid_r - 1)
        zbuf = np.full((grid_r, grid_r), -1e9, dtype=np.float32)
        np.maximum.at(zbuf, (gy, gx), v_ref[:, 2].astype(np.float32))
        zbuf_front = maximum_filter(zbuf, size=3)
        depth_behind_front = zbuf_front[gy, gx] - v_ref[:, 2].astype(np.float32)

        base_v_gpu = torch.tensor(np.asarray(m_base.vertices, dtype=np.float32), device="cuda").contiguous()
        base_f_gpu = torch.tensor(np.asarray(m_base.faces, dtype=np.int32), device="cuda").contiguous()
        bvh_base = cumesh.cuBVH(base_v_gpu, base_f_gpu)
        q_gpu = torch.tensor(v_ref.astype(np.float32), device="cuda").contiguous()
        dists, face_ids, uvw = bvh_base.unsigned_distance(q_gpu, return_uvw=True)
        tri_v = base_v_gpu[base_f_gpu[face_ids.long()]]
        closest_base = (tri_v * uvw.unsqueeze(-1)).sum(dim=1).cpu().numpy().astype(np.float64)
        dists_np = dists.cpu().numpy()
        del base_v_gpu, base_f_gpu, bvh_base, q_gpu, dists, face_ids, uvw, tri_v

        def _smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
            t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
            return t * t * (3.0 - 2.0 * t)

        near_gate = 1.0 - _smoothstep(0.012 * s_base, 0.028 * s_base, dists_np)
        occ_gate = _smoothstep(0.010 * s_base, 0.030 * s_base, depth_behind_front)
        w_rear = _smoothstep(0.35, 0.78, -vn[:, 2]) * near_gate * occ_gate
        rear_blended_frac = float((w_rear > 0.5).mean())
        v_fused = v_ref * (1.0 - w_rear[:, None]) + closest_base * w_rear[:, None]
    else:
        v_fused = v_ref

    # 3. Direct GPU QEM simplification (preserves full 1536^3 face detail without 1024 voxel downsampling).
    cm = cumesh.CuMesh()
    cm.init(
        torch.tensor(v_fused.astype(np.float32), device="cuda").contiguous(),
        torch.tensor(f_ref.astype(np.int32), device="cuda").contiguous(),
    )
    cm.fill_holes(max_hole_perimeter=3e-2)
    target = int(args.decimation_target)
    if target > 0 and cm.num_faces > target:
        cm.simplify(target, verbose=False)
    cm.unify_face_orientations()
    ov, of = cm.read()
    verts = ov.detach().cpu().numpy().astype(np.float32)
    tris = of.detach().cpu().numpy().astype(np.int32)
    del cm, ov, of
    torch.cuda.empty_cache()

    # 4. Strict 2-manifold cleanup + float32 pinch-edge nudging.
    solid = md.Manifold(md.Mesh(
        vert_properties=np.ascontiguousarray(verts, dtype=np.float32),
        tri_verts=np.ascontiguousarray(tris, dtype=np.uint32),
    ))
    manifold_ok = solid.status() == md.Error.NoError and not solid.is_empty()
    if manifold_ok:
        raw = solid.to_mesh()
        v = np.array(raw.vert_properties[:, :3], dtype=np.float64)
        f = np.array(raw.tri_verts, dtype=np.int64)
        clean = trimesh.Trimesh(v, f, process=False)
        if len(v) > 0:
            max_ext = float(np.max(v.max(axis=0) - v.min(axis=0)))
            if max_ext > 0:
                quant = np.round(v / max_ext, 5)
                _, inv, counts = np.unique(quant, axis=0, return_inverse=True, return_counts=True)
                dup = counts[inv] > 1
                if np.any(dup):
                    v[dup] -= clean.vertex_normals[dup] * (max_ext * 1e-4)
                    clean = trimesh.Trimesh(v, f, process=False)
        shells = clean.split(only_watertight=False, repair=False)
        pos = [s for s in shells if s.is_watertight and s.volume > 0]
        if pos:
            max_vol = max(float(s.volume) for s in pos)
            kept = [s for s in pos if float(s.volume) >= max_vol * 1e-5 or len(s.faces) >= 200]
            clean = trimesh.util.concatenate(kept or [max(pos, key=lambda s: float(s.volume))])
        verts_out = np.asarray(clean.vertices, dtype=np.float64)
        tris_out = np.asarray(clean.faces, dtype=np.int64)
    else:
        verts_out = verts.astype(np.float64)
        tris_out = tris.astype(np.int64)

    wup = None
    if args.transforms and Path(args.transforms).is_file():
        meta = json.loads(Path(args.transforms).read_text(encoding="utf-8-sig"))
        cand = meta.get("world_up_transform")
        if cand is not None:
            arr = np.asarray(cand, dtype=np.float64)
            if arr.shape == (4, 4) and np.isfinite(arr).all():
                wup = arr

    p_canon_zup = np.column_stack([verts_out[:, 0], -verts_out[:, 2], verts_out[:, 1]])
    world_stl_written = None
    if args.output_world_stl:
        out_w = Path(args.output_world_stl).resolve()
        out_w.parent.mkdir(parents=True, exist_ok=True)
        if wup is not None:
            p_hom = np.column_stack([p_canon_zup, np.ones(len(p_canon_zup), dtype=np.float64)])
            p_world = (p_hom @ wup.T)[:, :3]
        else:
            p_world = p_canon_zup
        trimesh.Trimesh(p_world, tris_out, process=False).export(out_w)
        world_stl_written = str(out_w)

    if args.apply_world_up and wup is not None:
        p_hom = np.column_stack([p_canon_zup, np.ones(len(p_canon_zup), dtype=np.float64)])
        p_world = (p_hom @ wup.T)[:, :3]
        verts_glb = np.column_stack([p_world[:, 0], p_world[:, 2], -p_world[:, 1]])
    else:
        verts_glb = verts_out

    final_mesh = trimesh.Trimesh(verts_glb, tris_out, process=False)
    final_mesh.export(out_glb)
    return {
        "ok": True,
        "command": "fuse-p2",
        "output": str(out_glb),
        "world_stl": world_stl_written,
        "metrics": {
            "total_s": round(time.perf_counter() - t0, 2),
            "neg_shells_dropped": int(neg_shells_dropped),
            "rear_blended_frac": round(rear_blended_frac, 4),
            "exported_vertices": int(len(final_mesh.vertices)),
            "exported_faces": int(len(final_mesh.faces)),
            "watertight": bool(final_mesh.is_watertight),
            "manifold_cleaned": bool(manifold_ok),
        },
    }


def main(argv: list[str] | None = None) -> int:
    default_cache = Path(os.getenv("U1_AI3D_CACHE_DIR", r"D:\u1_ai3d_cache"))
    parser = argparse.ArgumentParser(prog="pixal3d_mv_worker", allow_abbrev=False)
    parser.add_argument("--cache-dir", type=Path, default=default_cache)
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("smoke", help="Verify PyTorch/CUDA extensions and local weights")

    est = sub.add_parser("estimate-cameras", help="Estimate multi-view poses, intrinsics and depths with MapAnything")
    est.add_argument("--images", nargs="+", required=True)
    est.add_argument("--view-ids", nargs="+")
    est.add_argument("--alpha-masks", nargs="+")
    est.add_argument("--weights-dir", type=Path, default=default_cache / "weights" / "map_anything_apache")
    est.add_argument("--out-dir", type=Path, required=True)
    est.add_argument("--resolution-set", type=int, choices=(504, 512, 518), default=518)
    est.add_argument("--case-id", default="mapanything_estimated")

    rec = sub.add_parser("reconstruct", help="Run shape-only Pixal3D MV reconstruction from transforms.json")
    rec.add_argument("--transforms", type=Path, required=True)
    rec.add_argument("--output", type=Path, required=True)
    rec.add_argument("--weights-dir", type=Path, default=default_cache / "weights" / "pixal3d_mv")
    rec.add_argument("--dinov3-dir", type=Path, default=default_cache / "weights" / "dinov3_vitl16")
    rec.add_argument("--resolution", type=int, choices=(1024, 1536), default=1024)
    rec.add_argument("--seed", type=int, default=42)
    rec.add_argument("--max-num-tokens", type=int, default=49152)
    rec.add_argument("--remesh-band", type=float, default=1.0)
    rec.add_argument("--decimation-target", type=int, default=1_000_000)
    rec.add_argument("--no-low-vram", action="store_true")
    rec.add_argument("--no-vh-carve", action="store_true")
    rec.add_argument("--apply-world-up", action="store_true")
    rec.add_argument("--output-world-stl", type=Path)
    rec.add_argument("--ss-steps", type=int, default=12)
    rec.add_argument("--ss-cfg", type=float, default=7.5)
    rec.add_argument("--ss-guidance-rescale", type=float, default=0.7)
    rec.add_argument("--ss-rescale-t", type=float, default=5.0)
    rec.add_argument("--shape-steps", type=int, default=12)
    rec.add_argument("--shape-cfg", type=float, default=7.5)
    rec.add_argument("--shape-guidance-rescale", type=float, default=0.5)
    rec.add_argument("--shape-rescale-t", type=float, default=3.0)

    fuse = sub.add_parser("fuse-p2", help="Visibility-safe directional fusion of P2 front refiner with P1 MV base")
    fuse.add_argument("--refined-glb", type=Path, required=True)
    fuse.add_argument("--base-glb", type=Path, required=True)
    fuse.add_argument("--output", type=Path, required=True)
    fuse.add_argument("--transforms", type=Path)
    fuse.add_argument("--decimation-target", type=int, default=1_000_000)
    fuse.add_argument("--no-rear-blend", action="store_true")
    fuse.add_argument("--apply-world-up", action="store_true")
    fuse.add_argument("--output-world-stl", type=Path)

    args = parser.parse_args(argv)
    real_stdout = sys.stdout
    try:
        with contextlib.redirect_stdout(sys.stderr):
            if args.cmd == "smoke":
                payload = _cmd_smoke(args)
            elif args.cmd == "estimate-cameras":
                payload = _cmd_estimate_cameras(args)
            elif args.cmd == "reconstruct":
                payload = _cmd_reconstruct(args)
            elif args.cmd == "fuse-p2":
                payload = _cmd_fuse_p2(args)
            else:
                raise ValueError(f"Unknown command: {args.cmd}")
    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        payload = {"ok": False, "command": args.cmd, "error": f"{type(exc).__name__}: {exc}"}

    real_stdout.write(json.dumps(payload, indent=2) + "\n")
    real_stdout.flush()
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
