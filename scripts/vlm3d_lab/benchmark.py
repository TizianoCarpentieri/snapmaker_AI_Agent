"""4-Pillar objective benchmark scorecard for comparing 3D meshes vs Rodin & FDM printability.

All candidates are evaluated in the EXACT same canonical millimeter coordinate system
(Z-up, base at Z=0, target height = 150.0 mm) using a single global rigid/Sim(3) alignment.
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw
import trimesh

from u1tools.eval3d import PinholeCamera, contour_metrics, make_look_at_camera, render_pinhole
from u1tools.mesh import load_mesh

REPO_ROOT = Path(__file__).resolve().parents[2]
SWING_ROOT = Path(r"D:\u1_ai3d_cache\tmp\test_swing")
SWING_VIEWS_DIR = SWING_ROOT / "views"
SWING_CAMERAS_JSON = SWING_ROOT / "cameras_4views_8deg.json"
BENCHMARK_DIR = REPO_ROOT / "models" / "vlm3d_benchmark"


def load_input_masks(views_dir: Path = SWING_VIEWS_DIR) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Return {view_id: (rgb_uint8, bool_mask)} for front/right/back/left input images."""
    out: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for vid in ("front", "right", "back", "left"):
        p = views_dir / f"{vid}.png"
        with Image.open(p) as im:
            arr = np.asarray(im.convert("RGBA"), dtype=np.uint8)
        if np.any(arr[:, :, 3] < 250):
            mask = arr[:, :, 3] >= 128
            a = arr[:, :, 3:4].astype(np.float32) / 255.0
            rgb = np.clip(arr[:, :, :3].astype(np.float32) * a + 245.0 * (1.0 - a), 0, 255).astype(np.uint8)
        else:
            rgb = arr[:, :, :3]
            mask = np.any(rgb < 248, axis=-1)
        out[vid] = (rgb, mask)
    return out


def build_mm_cameras(
    target_height_mm: float = 150.0,
    cameras_json: Path = SWING_CAMERAS_JSON,
    views_dir: Path = SWING_VIEWS_DIR,
) -> dict[str, PinholeCamera]:
    """Convert canonical turnaround rig to exact print-millimeter Z-up frame (Z in [0, 150 mm]).

    Calibrates distance D_mm and camera elevation Z_cam directly from the front silhouette
    so a 150 mm Z-up subject projects 1:1 onto the 1074x1074 turnaround inputs.
    """
    raw = json.loads(cameras_json.read_text(encoding="utf-8"))
    _, front_mask = load_input_masks(views_dir)["front"]
    ys = np.where(np.any(front_mask, axis=1))[0]
    y_top, y_bot = float(ys[0]), float(ys[-1])
    h_px = y_bot - y_top + 1.0
    y_mid = 0.5 * (y_top + y_bot)

    # The turnaround sheet views (front/right/back/left) are true orthographic renders
    # (front & rear base edges both sit at v=1004 with zero foreshortening). Using a tight
    # telecentric pinhole (hfov = 0.5 deg -> d_mm ~ 20,000 mm) eliminates perspective bias
    # while remaining 100% compatible with PinholeCamera & render_pinhole.
    w_img = int(raw["views"][0]["width"])
    hfov_ortho = math.radians(0.5)
    fy = w_img / (2.0 * math.tan(hfov_ortho / 2.0))
    cy = float(raw["views"][0]["intrinsics"]["cy"])
    d_mm = fy * target_height_mm / h_px
    z_cam = 0.5 * target_height_mm + (y_mid - cy) * d_mm / fy

    cams: dict[str, PinholeCamera] = {}
    for v in raw["views"]:
        d = dict(v)
        d["intrinsics"] = {
            "fx": fy,
            "fy": fy,
            "cx": float(v["intrinsics"]["cx"]),
            "cy": cy,
            "hfov_rad": hfov_ortho,
            "distortion": [0.0, 0.0, 0.0, 0.0, 0.0],
        }
        c2w = np.asarray(d["camera_to_world"], dtype=np.float64)
        r_orig = float(np.hypot(c2w[0, 3], c2w[1, 3]))
        scale = d_mm / max(r_orig, 1e-9)
        c2w[0, 3] *= scale
        c2w[1, 3] *= scale
        c2w[2, 3] = z_cam
        d["camera_to_world"] = c2w.tolist()
        d["near"] = 100.0
        d["far"] = 100000.0
        cams[d["id"]] = PinholeCamera.from_dict(d)
    return cams


def normalize_mesh_to_150mm(
    mesh: trimesh.Trimesh,
    *,
    target_height_mm: float = 150.0,
    rot_z_deg: float = 0.0,
) -> trimesh.Trimesh:
    """Scale uniformly to target Z height, optionally rotate around Z, and place base on Z=0."""
    m = mesh.copy()
    if abs(rot_z_deg) > 1e-6:
        m.apply_transform(trimesh.transformations.rotation_matrix(math.radians(rot_z_deg), [0, 0, 1]))
    bmin, bmax = m.bounds
    h = float(bmax[2] - bmin[2])
    if h <= 1e-9:
        raise ValueError("Degenerate mesh with zero Z height.")
    s = target_height_mm / h
    m.apply_scale(s)
    bmin, bmax = m.bounds
    cx = 0.5 * (bmin[0] + bmax[0])
    cy = 0.5 * (bmin[1] + bmax[1])
    m.apply_translation([-cx, -cy, -bmin[2]])
    return m


def align_mesh_global_xy_to_views(
    mesh: trimesh.Trimesh,
    cameras_mm: dict[str, PinholeCamera],
    input_masks: dict[str, tuple[np.ndarray, np.ndarray]],
    *,
    allow_rot_z_search: bool = True,
) -> tuple[trimesh.Trimesh, dict[str, Any]]:
    """Find ONE global rigid Z-rotation + (tx, ty) translation maximizing silhouette IoU on clean views (front + left).

    Never scales axes anisotropically and never aligns parts separately.
    """
    # Check 0, 90, 180, 270 deg coarse Z orientation on low-res front+left renders first.
    def _lowres_cam(cam: PinholeCamera, size: int = 256) -> PinholeCamera:
        s = size / float(cam.width)
        d = cam.to_dict()
        d["width"] = size
        d["height"] = size
        d["intrinsics"]["fx"] *= s
        d["intrinsics"]["fy"] *= s
        d["intrinsics"]["cx"] *= s
        d["intrinsics"]["cy"] *= s
        return PinholeCamera.from_dict(d)

    def _resize_mask(mask: np.ndarray, size: int = 256) -> np.ndarray:
        im = Image.fromarray((mask.astype(np.uint8) * 255), mode="L").resize((size, size), Image.Resampling.NEAREST)
        return np.asarray(im) >= 128

    cam_f_lr = _lowres_cam(cameras_mm["front"], 256)
    cam_l_lr = _lowres_cam(cameras_mm["left"], 256)
    mask_f_lr = _resize_mask(input_masks["front"][1], 256)
    mask_l_lr = _resize_mask(input_masks["left"][1], 256)

    # Decimate a fast proxy for alignment search if mesh is huge (>120k faces)
    proxy = mesh
    if len(mesh.faces) > 120_000:
        # Subsample vertices/faces via bounding-box or fast strided face check? No: render_pinhole on 1M faces
        # at 256px is actually very fast (~0.35s) because backface culling + small bboxes!
        proxy = mesh

    def _iou(a: np.ndarray, b: np.ndarray) -> float:
        u = int(np.sum(a | b))
        return float(np.sum(a & b) / u) if u else 1.0

    best_deg = 0.0
    if allow_rot_z_search:
        best_score = -1.0
        for deg in (0.0, 90.0, 180.0, 270.0):
            cand = proxy.copy()
            if deg != 0.0:
                cand.apply_transform(trimesh.transformations.rotation_matrix(math.radians(deg), [0, 0, 1]))
            # Match 2D mask centroid X (front) and Y (left) first for fair comparison.
            rf = render_pinhole(cand, cam_f_lr)
            rl = render_pinhole(cand, cam_l_lr)
            # Compute shift in pixels -> mm
            score = 0.0
            for r_m, t_m in ((rf.mask, mask_f_lr), (rl.mask, mask_l_lr)):
                if np.any(r_m) and np.any(t_m):
                    dx = int(round(np.mean(np.where(t_m)[1]) - np.mean(np.where(r_m)[1])))
                    shifted = np.roll(r_m, dx, axis=1)
                    score += _iou(shifted, t_m)
            if score > best_score:
                best_score = score
                best_deg = deg

    aligned = mesh.copy()
    if best_deg != 0.0:
        aligned.apply_transform(trimesh.transformations.rotation_matrix(math.radians(best_deg), [0, 0, 1]))

    # Now compute exact (tx, ty) translation in mm from front (controls +X) and left (controls -Y).
    # Note: in front camera, +X_world -> +u; in left camera (-X looking +X? check c2w).
    # In cameras_4views_8deg.json:
    #   front: cam at (0, -D, z), right=+X -> u increases with +X_world
    #   left:  cam at (-D, 0, z), right=-Y -> u increases with -Y_world
    # Optimize (tx, ty) via coarse-to-fine grid search directly maximizing front+left IoU at 256px.
    cam_f = cam_f_lr
    cam_l = cam_l_lr
    mm_per_px = float(np.linalg.norm(cam_f.camera_to_world[:3, 3][:2])) / cam_f.fx

    rf0 = render_pinhole(aligned, cam_f)
    rl0 = render_pinhole(aligned, cam_l)
    # Initial guess from silhouette X centroids (bottom 15% base strip is most reliable!)
    def _base_cx(m: np.ndarray) -> float:
        ys, xs = np.where(m)
        if len(xs) == 0:
            return 128.0
        y_cut = ys.max() - max(4, int(0.10 * (ys.max() - ys.min())))
        return float(np.mean(xs[ys >= y_cut]))

    tx0 = (_base_cx(mask_f_lr) - _base_cx(rf0.mask)) * mm_per_px
    # On left camera, right axis is c2w[:3, 0] = [0, -1, 0], so du > 0 corresponds to dY < 0
    ty0 = -(_base_cx(mask_l_lr) - _base_cx(rl0.mask)) * mm_per_px

    best_tx, best_ty = tx0, ty0
    best_iou = -1.0
    for step_mm, span in ((2.0, 6.0), (0.5, 2.0)):
        xs_try = np.arange(best_tx - span, best_tx + span + 1e-6, step_mm)
        ys_try = np.arange(best_ty - span, best_ty + span + 1e-6, step_mm)
        for tx in xs_try:
            m_try = aligned.copy()
            m_try.apply_translation([tx, best_ty, 0.0])
            sc = _iou(render_pinhole(m_try, cam_f).mask, mask_f_lr)
            if sc > best_iou:
                best_iou = sc
                best_tx = float(tx)
        best_iou_l = -1.0
        for ty in ys_try:
            m_try = aligned.copy()
            m_try.apply_translation([best_tx, ty, 0.0])
            sc = _iou(render_pinhole(m_try, cam_l).mask, mask_l_lr)
            if sc > best_iou_l:
                best_iou_l = sc
                best_ty = float(ty)

    aligned.apply_translation([best_tx, best_ty, 0.0])
    # Re-snap Z min exactly to 0.0
    bmin = aligned.bounds[0]
    aligned.apply_translation([0.0, 0.0, -float(bmin[2])])
    return aligned, {
        "rot_z_deg": best_deg,
        "tx_mm": round(best_tx, 3),
        "ty_mm": round(best_ty, 3),
        "extents_mm": [round(float(x), 3) for x in aligned.extents],
        "bounds_min_mm": [round(float(x), 3) for x in aligned.bounds[0]],
        "bounds_max_mm": [round(float(x), 3) for x in aligned.bounds[1]],
    }


def render_7_views_and_closeups(
    mesh: trimesh.Trimesh,
    cameras_mm: dict[str, PinholeCamera],
    out_dir: Path,
    *,
    label: str,
) -> dict[str, Any]:
    """Render standardized 4 turnaround views + 7 inspection views + 4 detail close-ups."""
    out_dir.mkdir(parents=True, exist_ok=True)
    renders_turn: dict[str, Any] = {}
    for vid in ("front", "right", "back", "left"):
        r = render_pinhole(mesh, cameras_mm[vid], base_color=(198, 200, 204))
        Image.fromarray(r.rgb).save(out_dir / f"turn_{vid}.png")
        renders_turn[vid] = r

    # 7-view inspection board (iso_34, front, right, rear, left, top, bottom)
    bmin, bmax = mesh.bounds
    center = 0.5 * (bmin + bmax)
    diag = float(np.linalg.norm(bmax - bmin))
    dist = diag * 1.45
    sz = 480
    views_7 = [
        ("iso34", center + np.array([-0.55, -0.75, 0.35]) * dist, (0, 0, 1)),
        ("front", center + np.array([0.0, -1.0, 0.0]) * dist, (0, 0, 1)),
        ("right", center + np.array([1.0, 0.0, 0.0]) * dist, (0, 0, 1)),
        ("rear", center + np.array([0.0, 1.0, 0.0]) * dist, (0, 0, 1)),
        ("left", center + np.array([-1.0, 0.0, 0.0]) * dist, (0, 0, 1)),
        ("top", center + np.array([0.0, -0.001, 1.0]) * dist, (0, 1, 0)),
        ("bottom", center + np.array([0.0, 0.001, -1.0]) * dist, (0, 1, 0)),
    ]
    tiles = []
    for vname, eye, up in views_7:
        cam = make_look_at_camera(vname, eye, center, width=sz, height=sz, hfov_deg=34.0, up=up, near=5.0)
        rr = render_pinhole(mesh, cam, base_color=(196, 200, 206))
        im = Image.fromarray(rr.rgb)
        ImageDraw.Draw(im).text((8, 8), f"{label} · {vname}", fill=(20, 20, 20))
        im.save(out_dir / f"view_{vname}.png")
        tiles.append(im)

    # Compose 2x4 board (7 views + crown 3/4 closeup)
    # 4 standardized close-up cameras (anchored to canonical 150 mm coordinates):
    #   Face center ~ (0, 10, 100), Hands ~ (0, -12, 85), Rocks/Base ~ (0, 0, 15), Crown 3/4 ~ (0, 10, 102)
    face_c = np.array([0.0, 8.0, 100.0])
    hands_c = np.array([0.0, -5.0, 82.0])
    rocks_c = np.array([0.0, 0.0, 14.0])
    closeups = [
        ("face_front", face_c + np.array([0.0, -180.0, 0.0]), face_c, 12.5),
        ("face_left", face_c + np.array([-180.0, 0.0, 0.0]), face_c, 12.5),
        ("crown_34", face_c + np.array([-110.0, -130.0, 45.0]), face_c + np.array([0.0, 0.0, 2.0]), 14.0),
        ("hands_34", hands_c + np.array([-90.0, -160.0, 25.0]), hands_c, 18.0),
        ("rocks_34", rocks_c + np.array([-130.0, -180.0, 75.0]), rocks_c, 26.0),
    ]
    cu_imgs: dict[str, Image.Image] = {}
    for cname, eye, tgt, fov in closeups:
        cam = make_look_at_camera(cname, eye, tgt, width=512, height=512, hfov_deg=fov, near=5.0)
        rr = render_pinhole(mesh, cam, base_color=(196, 200, 206))
        im = Image.fromarray(rr.rgb)
        ImageDraw.Draw(im).text((10, 10), f"{label} · {cname}", fill=(20, 20, 20))
        im.save(out_dir / f"closeup_{cname}.png")
        cu_imgs[cname] = im

    # 7-view + crown_34 board (4x2)
    board_7 = Image.new("RGB", (sz * 4, sz * 2), (240, 240, 240))
    all8 = tiles + [cu_imgs["crown_34"].resize((sz, sz), Image.Resampling.LANCZOS)]
    for idx, im in enumerate(all8):
        board_7.paste(im, ((idx % 4) * sz, (idx // 4) * sz))
    board_7.save(out_dir / "board_7views.jpg", quality=92)

    # 5-closeup strip
    strip = Image.new("RGB", (512 * 5, 512), (240, 240, 240))
    for idx, cname in enumerate(("face_front", "face_left", "crown_34", "hands_34", "rocks_34")):
        strip.paste(cu_imgs[cname], (idx * 512, 0))
    strip.save(out_dir / "board_closeups.jpg", quality=92)

    return renders_turn


def run_u1_json(args: list[str], *, timeout: int = 600) -> dict[str, Any]:
    """Run python scripts/u1 ... and parse its JSON stdout."""
    cmd = [sys.executable, str(REPO_ROOT / "scripts" / "u1"), *args]
    proc = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, errors="replace", timeout=timeout)
    txt = (proc.stdout or "").strip()
    try:
        data = json.loads(txt)
    except Exception:
        data = {"ok": False, "rc": proc.returncode, "stdout": txt[:800], "stderr": (proc.stderr or "")[-800:]}
    data["_returncode"] = proc.returncode
    return data


def evaluate_candidate_full(
    stl_path: Path,
    name: str,
    out_dir: Path,
    *,
    cameras_mm: dict[str, PinholeCamera] | None = None,
    input_masks: dict[str, tuple[np.ndarray, np.ndarray]] | None = None,
    run_slice: bool = True,
    allow_rot_z_search: bool = True,
) -> dict[str, Any]:
    """Run the full 4-pillar benchmark on one candidate STL."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cams = cameras_mm or build_mm_cameras()
    masks = input_masks or load_input_masks()

    raw_mesh = load_mesh(stl_path)
    norm_mesh = normalize_mesh_to_150mm(raw_mesh, target_height_mm=150.0)
    aligned_mesh, align_info = align_mesh_global_xy_to_views(
        norm_mesh, cams, masks, allow_rot_z_search=allow_rot_z_search,
    )
    aligned_stl = out_dir / f"{name}_150mm_aligned.stl"
    aligned_mesh.export(aligned_stl)

    # Pillar A: Multi-view 2D silhouette metrics against turnaround inputs (single global transform)
    renders_turn = render_7_views_and_closeups(aligned_mesh, cams, out_dir / "renders", label=name)
    mv_metrics: dict[str, Any] = {}
    for vid in ("front", "left", "right", "back"):
        ref_rgb, ref_mask = masks[vid]
        cand_r = renders_turn[vid]
        mv_metrics[vid] = contour_metrics(ref_mask, cand_r.mask)
        # Save overlay image (green=ref, magenta=cand, yellow=match)
        from u1tools.eval3d import _silhouette_contour
        c_ref = _silhouette_contour(ref_mask)
        c_cand = _silhouette_contour(cand_r.mask)
        ov = (0.5 * ref_rgb.astype(np.float32) + 0.5 * cand_r.rgb.astype(np.float32)).astype(np.uint8)
        ov[c_ref & ~c_cand] = [20, 210, 60]
        ov[c_cand & ~c_ref] = [230, 30, 170]
        ov[c_ref & c_cand] = [245, 210, 30]
        Image.fromarray(ov).save(out_dir / "renders" / f"overlay_{vid}.png")

    clean_iou = round(0.5 * (mv_metrics["front"]["iou"] + mv_metrics["left"]["iou"]), 4)
    clean_p95 = round(0.5 * (mv_metrics["front"]["p95_px"] + mv_metrics["left"]["p95_px"]), 2)

    # Pillar D: Real DfAM + 3MF handoff + Snapmaker Orca 2.4.2 slicing + check-gcode
    dfam = run_u1_json(["dfam", str(aligned_stl)])
    handoff_dir = out_dir / "handoff"
    handoff = run_u1_json(["handoff", str(aligned_stl), "-d", str(handoff_dir), "--name", name])
    part_3mf = handoff_dir / "part.3mf"

    slice_info: dict[str, Any] = {"skipped": not run_slice}
    gcode_check: dict[str, Any] = {"skipped": not run_slice}
    if run_slice and part_3mf.is_file():
        slice_dir = out_dir / "slice"
        slice_dir.mkdir(parents=True, exist_ok=True)
        # Use Snapmaker U1 verified organic tree support baseline from docs/KNOWLEDGE.md
        override_cfg = slice_dir / "process_organic.json"
        base_proc = json.loads((REPO_ROOT / "profiles/local/snapmaker-u1/process.json").read_text(encoding="utf-8"))
        base_proc.update({
            "enable_support": "1",
            "support_type": "tree(auto)",
            "support_style": "organic",
            "tree_support_wall_count": "1",
            "support_threshold_angle": "25",
            "support_critical_regions_only": "0",
            "support_on_build_plate_only": "1",
            "support_top_z_distance": "0.18",
            "support_interface_spacing": "0.2",
            "layer_height": "0.16",
            "initial_layer_print_height": "0.2",
            "wall_loops": "3",
            "sparse_infill_density": "10%",
        })
        override_cfg.write_text(json.dumps(base_proc, indent=2), encoding="utf-8")
        # Invoke Snapmaker Orca 2.4.2 CLI without --export-3mf (which triggers 0xC0000005 on 2.4.2 CLI
        # when given a directory path) so it writes plate_1.gcode cleanly, then validate with u1 check-gcode!
        from u1tools.paths import which_slicer
        import time as _time
        _, slicer_bin = which_slicer(preferred_type="snapmaker-orca", cli_only=True)
        if slicer_bin is not None:
            t_sl = _time.perf_counter()
            mach_p = (REPO_ROOT / "profiles/local/snapmaker-u1/machine.json").resolve()
            fil_p = (REPO_ROOT / "profiles/local/snapmaker-u1/filament_default.json").resolve()
            cmd_orca = [
                str(slicer_bin),
                "--slice", "0",
                "--outputdir", str(slice_dir.resolve()),
                "--load-settings", f"{mach_p};{override_cfg.resolve()}",
                "--load-filaments", ";".join([str(fil_p)] * 4),
                "--arrange", "1",
                str(part_3mf.resolve()),
            ]
            p_sl = subprocess.run(cmd_orca, capture_output=True, text=True, errors="replace", timeout=600)
            elapsed_sl = round(_time.perf_counter() - t_sl, 2)
            gcodes = sorted(slice_dir.glob("*.gcode"))
            if p_sl.returncode == 0 and gcodes:
                gp = gcodes[0]
                slice_info = {"ok": True, "elapsed_s": elapsed_sl, "gcode": str(gp)}
                gcode_check = run_u1_json(["check-gcode", str(gp)], timeout=300)
            else:
                slice_info = {"ok": False, "elapsed_s": elapsed_sl, "returncode": p_sl.returncode, "error": (p_sl.stderr or p_sl.stdout)[-600:]}
        else:
            slice_info = {"ok": False, "error": "snapmaker-orca CLI binary not found"}

    report = {
        "name": name,
        "source_stl": str(stl_path),
        "aligned_stl": str(aligned_stl),
        "triangles": int(len(aligned_mesh.faces)),
        "vertices": int(len(aligned_mesh.vertices)),
        "alignment": align_info,
        "pillar_a_multiview": {
            "clean_mean_iou_front_left": clean_iou,
            "clean_mean_p95_px_front_left": clean_p95,
            "per_view": mv_metrics,
        },
        "pillar_d_fdm": {
            "dfam_ok": dfam.get("ok"),
            "watertight": dfam.get("watertight"),
            "winding_consistent": dfam.get("winding_consistent"),
            "volume_cm3": round(float(dfam.get("volume_mm3", 0.0)) / 1000.0, 2),
            "bed_contact_area_mm2": dfam.get("bed_contact_area_mm2"),
            "min_wall_mm": dfam.get("min_wall_mm"),
            "min_wall_at_mm": dfam.get("min_wall_at_mm"),
            "overhang_area_mm2": (dfam.get("overhang") or {}).get("area_mm2"),
            "issues": dfam.get("issues"),
            "part_3mf": str(part_3mf) if part_3mf.is_file() else None,
            "slice": {
                k: slice_info.get(k)
                for k in ("ok", "elapsed_s", "gcode", "gcode_3mf", "output", "error")
                if k in slice_info
            },
            "gcode_check": {
                "ok": gcode_check.get("ok"),
                "summary_it": gcode_check.get("summary_it"),
                "estimated_time_s": (gcode_check.get("metadata") or {}).get("estimated_time_seconds"),
                "estimated_time_str": (gcode_check.get("metadata") or {}).get("estimated_time_str"),
                "filament_used_g": (gcode_check.get("metadata") or {}).get("filament_used_g"),
                "extrusion_bbox": gcode_check.get("extrusion_bbox"),
                "issues": gcode_check.get("issues"),
            },
        },
        "renders": {
            "board_7views": str(out_dir / "renders" / "board_7views.jpg"),
            "board_closeups": str(out_dir / "renders" / "board_closeups.jpg"),
        },
    }
    (out_dir / "scorecard.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Run 4-pillar benchmark on a candidate STL.")
    ap.add_argument("stl", type=Path)
    ap.add_argument("--name", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--no-slice", action="store_true")
    args = ap.parse_args()
    res = evaluate_candidate_full(args.stl, args.name, args.out, run_slice=not args.no_slice)
    print(json.dumps(res, indent=2, ensure_ascii=False))
