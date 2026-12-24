"""Prepare VLM-guided inputs for the local RTX 3090 parameter-tuning experiments:
  1. donna_nera_oro:
     - Verify/generate exact-framing BiRefNet RGBA cutouts for all 4 real photos
     - Apply skin-masked FFT horizontal layer-line notch filter on front photo (v1)
     - Measure pedestal ellipse aspect ratio -> exact camera elevation angle
     - Save visual inspection boards (4 cutouts + FFT before/after zoom)
  2. test_swing:
     - Inspect existing regional masks + build VLM hands-conflict confidence mask
       (mitigating the 25-px hand height mismatch discovered in Phase 1 triangulation)
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter

from u1tools.pixal3d_mv import matte_preserve_framing
from vlm3d_lab.benchmark import REPO_ROOT

OUT_ROOT = REPO_ROOT / "models" / "local_tuning_rnd"
DONNA_ORIG = REPO_ROOT / "models" / "donna_nera_oro" / "input_orig"
SWING_ROOT = Path(r"D:\u1_ai3d_cache\tmp\test_swing")


def destripe_fdm_layer_lines_fft(rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Attenuate horizontal FDM layer-line periodicities via targeted 2D FFT notch filter
    strictly on skin regions (face cheeks/forehead, neck, chest), preserving eyelids, lips,
    hair ridges and all 5 golden butterflies untouched.
    """
    h, w = rgb.shape[:2]
    out = rgb.astype(np.float32).copy()

    # Build soft semantic skin mask on 1200x1600 scultura_donna_nera_oro_v1.jpg
    # Visually verified coordinates on 1200x1600:
    #   Forehead & cheeks & chin: x in [500..770], y in [305..645]
    #   PROTECT eyes/brows/nose/lips tight ellipses so detail stays razor sharp!
    #   Neck & chest/decollete:   x in [450..880], y in [630..1180]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    # Smooth skin mask (face + neck + chest)
    face_skin = ((xx - 645.0) / 145.0) ** 2 + ((yy - 485.0) / 170.0) ** 2 <= 1.0
    neck_chest = ((xx - 660.0) / 235.0) ** 2 + ((yy - 900.0) / 280.0) ** 2 <= 1.0
    skin_mask = (face_skin | neck_chest) & (alpha >= 128)

    # Exclude bright golden butterflies (high saturation / warm yellow-gold R > B + 35)
    is_gold = (rgb[:, :, 0].astype(np.int32) - rgb[:, :, 2].astype(np.int32)) > 32
    skin_mask &= ~is_gold

    # Exclude fine facial identity lines: closed eyes, nostril rim, lip line
    eye_l = ((xx - 638.0) / 48.0) ** 2 + ((yy - 432.0) / 22.0) ** 2 <= 1.0
    eye_r = ((xx - 742.0) / 36.0) ** 2 + ((yy - 442.0) / 22.0) ** 2 <= 1.0
    lips = ((xx - 705.0) / 52.0) ** 2 + ((yy - 548.0) / 34.0) ** 2 <= 1.0
    nose_tip = ((xx - 718.0) / 32.0) ** 2 + ((yy - 488.0) / 30.0) ** 2 <= 1.0
    skin_mask &= ~(eye_l | eye_r | lips | nose_tip)

    soft_w = gaussian_filter(skin_mask.astype(np.float32), sigma=10.0)
    soft_w = np.clip(soft_w, 0.0, 1.0)

    # 2D FFT notch filter targeting horizontal stripes (vertical frequency fy in [0.045..0.32], |fx| <= 0.045)
    fy = np.fft.fftfreq(h)[:, None]  # cycles per pixel
    fx = np.fft.fftfreq(w)[None, :]
    # FDM layer lines on 1600px photo have wavelength ~4-14 px => |fy| in [0.06, 0.28], |fx| < 0.045
    notch_band = (
        np.exp(-0.5 * (fx / 0.022) ** 2)
        * (1.0 / (1.0 + np.exp(-80.0 * (np.abs(fy) - 0.055))))
        * (1.0 / (1.0 + np.exp(40.0 * (np.abs(fy) - 0.30))))
    )
    # Attenuate by 82% in the vertical stripe band
    gain = (1.0 - 0.82 * notch_band).astype(np.float32)

    filtered = np.empty_like(out)
    for c in range(3):
        F = np.fft.fft2(out[:, :, c])
        rec = np.real(np.fft.ifft2(F * gain)).astype(np.float32)
        # Also apply tiny 1D vertical bilateral-like blur (sigma_y=1.3, sigma_x=0.4) to tame residual aliasing
        rec_s = gaussian_filter(rec, sigma=(1.2, 0.35))
        filtered[:, :, c] = 0.65 * rec + 0.35 * rec_s

    blended = out * (1.0 - soft_w[:, :, None]) + filtered * soft_w[:, :, None]
    return np.clip(blended, 0, 255).astype(np.uint8)


def prepare_donna() -> dict[str, Any]:
    ddir = OUT_ROOT / "donna_inputs"
    ddir.mkdir(parents=True, exist_ok=True)
    # Exact view ordering for Pixal3D MV: front (0°), right (~74°), back (180°), left (~265°)
    ordered = [
        ("front", DONNA_ORIG / "scultura_donna_nera_oro_v1.jpg"),
        ("right", DONNA_ORIG / "02_scultura_donna_nera_oro_retro.jpg"),
        ("back",  DONNA_ORIG / "01_scultura_donna_nera_oro_lato.jpg"),
        ("left",  DONNA_ORIG / "03_scultura_donna_nera_oro_profilo.jpg"),
    ]
    matting_info = {}
    tiles = []
    for vid, src in ordered:
        dst = ddir / f"{vid}_rgba.png"
        if not dst.is_file():
            matting_info[vid] = matte_preserve_framing(src, dst, REPO_ROOT)
        else:
            matting_info[vid] = {"output": str(dst), "cached": True}
        with Image.open(dst) as im:
            arr = np.asarray(im.convert("RGBA"), dtype=np.uint8)
        a = arr[:, :, 3:4].astype(np.float32) / 255.0
        comp = np.clip(arr[:, :, :3].astype(np.float32) * a + 235.0 * (1.0 - a), 0, 255).astype(np.uint8)
        tile = Image.fromarray(comp).resize((360, 480), Image.Resampling.LANCZOS)
        ImageDraw.Draw(tile).text((10, 10), f"{vid} ({src.name})", fill=(15, 15, 15))
        tiles.append(tile)

    # 4-cutout visual audit strip
    strip = Image.new("RGB", (360 * 4, 480), (240, 240, 240))
    for i, t in enumerate(tiles):
        strip.paste(t, (i * 360, 0))
    strip.save(ddir / "audit_4cutouts.jpg", quality=92)

    # Create FFT de-striped front RGBA for Direct3D-V3 P2 testing
    with Image.open(ddir / "front_rgba.png") as im:
        f_arr = np.asarray(im.convert("RGBA"), dtype=np.uint8)
    destriped_rgb = destripe_fdm_layer_lines_fft(f_arr[:, :, :3], f_arr[:, :, 3])
    destriped_rgba = np.dstack([destriped_rgb, f_arr[:, :, 3]])
    Image.fromarray(destriped_rgba, mode="RGBA").save(ddir / "front_destriped_rgba.png")

    # Side-by-side face+chest zoom board (original vs FFT de-striped)
    crop = (430, 270, 920, 1020)
    im_o = Image.fromarray(f_arr[:, :, :3]).crop(crop)
    im_d = Image.fromarray(destriped_rgb).crop(crop)
    comp_fft = Image.new("RGB", (im_o.width * 2 + 12, im_o.height + 32), (240, 240, 240))
    comp_fft.paste(im_o, (0, 32))
    comp_fft.paste(im_d, (im_o.width + 12, 32))
    dr = ImageDraw.Draw(comp_fft)
    dr.text((10, 8), "ORIGINALE (righe FDM visibili)", fill=(20, 20, 20))
    dr.text((im_o.width + 22, 8), "FFT DE-STRIPED (pelle liscia, occhi/labbra/farfalle protetti)", fill=(20, 20, 20))
    comp_fft.save(ddir / "audit_fft_destripe.jpg", quality=93)

    # Estimate camera elevation from front base bottom-rim curvature (y_bot_mid - y_bot_edge) / half_width
    alpha = f_arr[:, :, 3] >= 128
    ys, xs = np.where(alpha)
    y_max = int(ys.max())
    # Look at bottom 120 px where the circular pedestal sits
    base_band = alpha[y_max - 120 : y_max + 1, :]
    row_widths = base_band.sum(axis=1)
    # Widest row of circular base rim gives diameter 2*a
    best_r = int(np.argmax(row_widths))
    y_rim = (y_max - 120) + best_r
    a_half = 0.5 * float(row_widths[best_r])
    b_half = float(y_max - y_rim)
    el_deg = round(math.degrees(math.asin(min(max(b_half / max(a_half, 1.0), 0.05), 0.7))), 1)

    meta = {
        "matting": matting_info,
        "estimated_elevation_deg": el_deg,
        "pedestal_rim_a_px": round(a_half, 1),
        "pedestal_rim_b_px": round(b_half, 1),
        "recommended_azimuths_deg": [0, 74, 180, 265],
        "recommended_hfov_deg": 35.5,
    }
    (ddir / "donna_prep_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def prepare_swing_masks() -> dict[str, Any]:
    """Build enhanced VLM confidence masks for test_swing that ALSO down-weight the 25-px
    hand-height inconsistency on left/right/back so Pixal3D MV stops smearing offset hands."""
    sdir = OUT_ROOT / "swing_inputs"
    sdir.mkdir(parents=True, exist_ok=True)
    # Start from proven regional_masks_v3 (right_confidence_v3.png + back_confidence_v3.png)
    # and add gentle down-weighting on the conflicting upper-hand zone in right (90 deg) & back (180 deg)
    # while keeping front (0 deg) and left (270 deg) clean!
    out_masks = {}
    for vid, src_m in (
        ("front", None),
        ("right", SWING_ROOT / "right_confidence_v3.png"),
        ("back",  SWING_ROOT / "back_confidence_v3.png"),
        ("left",  None),
    ):
        if src_m is not None and src_m.is_file():
            arr = np.asarray(Image.open(src_m).convert("L"), dtype=np.float32) / 255.0
        else:
            arr = np.ones((1074, 1074), dtype=np.float32)

        # In right.png (90 deg): hands & rope-grip band sits around u:[440..560], v:[425..535]
        # Because right.png has staggered hands (matching mirrored left) conflicting with front.png (level hands @ v=505),
        # down-weight ONLY the conflicting upper-hand spike zone in right (v:[425..490]) AND in back (v:[430..535])!
        if vid == "right":
            arr[420:492, 430:570] = np.minimum(arr[420:492, 430:570], 0.08)
        elif vid == "back":
            # Back view had detached left hand + body shift -> strongly attenuate hands/arms band
            arr[430:550, 380:700] = np.minimum(arr[430:550, 400:700] if False else arr[430:550, 380:700], 0.05)
        elif vid == "left":
            # In left.png (270 deg), upper right hand sits at u:[550..640], v:[435..485] (25px above front's v=505!)
            # Down-weight ONLY that upper staggered hand spike so front+lower-hand define clean symmetrical grips!
            arr[430:485, 535:645] = np.minimum(arr[430:485, 535:645], 0.12)

        arr = gaussian_filter(arr, sigma=4.0)
        dst = sdir / f"{vid}_conf_hands_v4.png"
        Image.fromarray(np.clip(arr * 255.0, 0, 255).astype(np.uint8), mode="L").save(dst)
        out_masks[vid] = str(dst)

    (sdir / "swing_masks_meta.json").write_text(json.dumps(out_masks, indent=2), encoding="utf-8")
    return out_masks


if __name__ == "__main__":
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    dm = prepare_donna()
    sm = prepare_swing_masks()
    print(json.dumps({"donna": dm, "swing_masks": sm}, indent=2))
