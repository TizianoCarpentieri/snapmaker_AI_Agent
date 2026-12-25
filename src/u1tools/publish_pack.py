"""Build a standardized Marketplace Publish Pack (files, DfAM, print settings, media, manifest)."""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any

from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root
from u1tools.profile import PrinterProfile, load_profile

SCHEMA_VERSION = "1.0"
ETSY_MAX_FILES = 5
ETSY_HARD_LIMIT_MB = 20.0
ETSY_SAFE_TARGET_MB = 19.5
ETSY_MAX_NAME_LEN = 70
ETSY_NAME_RE = re.compile(r"^[a-zA-Z0-9._-]{1,70}$")

_RENDER_VIEW_MAP = [
    ("iso", "hero_3_4"),
    ("front", "front"),
    ("left", "side_left"),
    ("right", "side_right"),
    ("rear", "back"),
    ("bottom", "bottom"),
]


def sanitize_slug(raw: str, max_len: int = 48) -> str:
    slug = re.sub(r"[^a-zA-Z0-9-]+", "-", raw.strip().lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    if not slug:
        slug = "model"
    return slug[:max_len].rstrip("-") or "model"


def _first_scalar(val: Any) -> Any:
    if isinstance(val, list):
        return val[0] if val else None
    return val


def _to_float(val: Any) -> float | None:
    v = _first_scalar(val)
    if v is None:
        return None
    try:
        return float(str(v).strip().rstrip("%"))
    except ValueError:
        return None


def _to_int(val: Any) -> int | None:
    f = _to_float(val)
    return None if f is None else int(round(f))


def _to_bool_flag(val: Any) -> bool | None:
    v = _first_scalar(val)
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in {"1", "true", "yes", "on"}:
        return True
    if s in {"0", "false", "no", "off", ""}:
        return False
    return None


def _normalize_slicer_name(app_meta: str | None) -> str:
    if not app_meta:
        return "none"
    s = app_meta.strip()
    m = re.match(r"^(Snapmaker[_ ]Orca|BambuStudio|OrcaSlicer|PrusaSlicer|SuperSlicer)[-_ ]?(.+)?$", s, re.IGNORECASE)
    if not m:
        return s
    brand_raw = m.group(1).lower().replace("_", " ")
    ver = (m.group(2) or "").strip()
    brand_map = {
        "snapmaker orca": "Snapmaker Orca",
        "bambustudio": "Bambu Studio",
        "orcaslicer": "OrcaSlicer",
        "prusaslicer": "PrusaSlicer",
        "superslicer": "SuperSlicer",
    }
    brand = brand_map.get(brand_raw, m.group(1))
    return f"{brand} {ver}".strip()


def _count_attr_occurrences(z: zipfile.ZipFile, member: str, attr_name: str) -> int:
    needle = f"{attr_name}=".encode("ascii")
    overlap = len(needle) + 8
    count = 0
    tail = b""
    with z.open(member, "r") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            buf = tail + chunk
            count += buf.count(needle)
            tail = buf[-overlap:] if len(buf) > overlap else buf
    return count


def inspect_3mf_metadata(path: Path) -> dict[str, Any]:
    """Read slicer origin, print settings, painted seam/color, and embedded thumbnails from a 3MF."""
    info: dict[str, Any] = {
        "slicer_origin": "none",
        "makerworld_print_profile_compatible": False,
        "has_embedded_gcode": False,
        "paint_seam_triangles": 0,
        "paint_color_triangles": 0,
        "distinct_extruders": [],
        "has_plate_thumbnail": False,
        "title": None,
        "print_settings": {},
    }
    if path.suffix.lower() != ".3mf" or not path.is_file():
        return info

    with zipfile.ZipFile(path, "r") as z:
        names = set(z.namelist())
        info["has_embedded_gcode"] = any(n.lower().endswith((".gcode", ".gco", ".g")) for n in names)
        info["has_plate_thumbnail"] = "Metadata/plate_1.png" in names

        if "3D/3dmodel.model" in names:
            model_hdr = z.read("3D/3dmodel.model").decode("utf-8", errors="replace")
            m_app = re.search(r'<metadata\s+name="Application"[^>]*>(.*?)</metadata>', model_hdr, re.DOTALL)
            if m_app:
                info["slicer_origin"] = _normalize_slicer_name(m_app.group(1))
            m_title = re.search(r'<metadata\s+name="Title"[^>]*>(.*?)</metadata>', model_hdr, re.DOTALL)
            if m_title and m_title.group(1).strip():
                info["title"] = m_title.group(1).strip()

        model_members = [n for n in names if n.lower().endswith(".model")]
        for member in model_members:
            info["paint_seam_triangles"] += _count_attr_occurrences(z, member, "paint_seam")
            info["paint_color_triangles"] += _count_attr_occurrences(z, member, "paint_color")

        if "Metadata/model_settings.config" in names:
            ms_xml = z.read("Metadata/model_settings.config").decode("utf-8", errors="replace")
            extruders = sorted(set(re.findall(r'<metadata\s+key="extruder"\s+value="([^"]+)"', ms_xml)))
            info["distinct_extruders"] = extruders

        cfg: dict[str, Any] = {}
        if "Metadata/project_settings.config" in names:
            try:
                cfg = json.loads(z.read("Metadata/project_settings.config").decode("utf-8-sig"))
            except Exception:
                cfg = {}

    if cfg:
        printer_id = str(_first_scalar(cfg.get("printer_settings_id")) or _first_scalar(cfg.get("printer_model")) or "").strip()
        nozzle_d = _to_float(cfg.get("nozzle_diameter"))
        if printer_id and nozzle_d is not None and f"{nozzle_d:g}" not in printer_id:
            printer_ref = f"{printer_id} ({nozzle_d:g} mm)"
        elif printer_id:
            printer_ref = printer_id
        elif nozzle_d is not None:
            printer_ref = f"{nozzle_d:g} mm nozzle"
        else:
            printer_ref = None

        seam_raw = str(_first_scalar(cfg.get("seam_position")) or "").strip()
        if info["paint_seam_triangles"] > 0:
            seam_pos = f"{seam_raw} + painted" if seam_raw else "painted"
        else:
            seam_pos = seam_raw or None

        brim_type = str(_first_scalar(cfg.get("brim_type")) or "").strip().lower()
        brim_req = None if not brim_type else brim_type not in {"no_brim", "none"}

        supports_req = _to_bool_flag(cfg.get("enable_support"))
        material = _first_scalar(cfg.get("filament_type"))
        info["print_settings"] = {
            "printer_ref": printer_ref,
            "material": str(material).strip() if material else None,
            "layer_height_mm": _to_float(cfg.get("layer_height")),
            "initial_layer_mm": _to_float(cfg.get("initial_layer_print_height")),
            "wall_loops": _to_int(cfg.get("wall_loops")),
            "infill_percent": _to_int(cfg.get("sparse_infill_density")),
            "infill_pattern": str(_first_scalar(cfg.get("sparse_infill_pattern")) or "").strip() or None,
            "supports_required": supports_req,
            "support_type": str(_first_scalar(cfg.get("support_type")) or "").strip() or None,
            "support_style": str(_first_scalar(cfg.get("support_style")) or "").strip() or None,
            "support_angle_deg": _to_int(cfg.get("support_threshold_angle")),
            "brim_required": brim_req,
            "seam_position": seam_pos,
        }

        slicer_low = info["slicer_origin"].lower()
        printer_low = printer_id.lower()
        info["makerworld_print_profile_compatible"] = (
            slicer_low.startswith("bambu studio") and "bambu" in printer_low
        )

    return info


def _zip_single_file(src: Path, dst_zip: Path, arcname: str | None = None) -> float:
    dst_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dst_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.write(src, arcname=arcname or src.name)
    return round(dst_zip.stat().st_size / (1024 * 1024), 2)


def _file_mb(path: Path) -> float:
    return round(path.stat().st_size / (1024 * 1024), 2)


def _validate_etsy_filename(name: str) -> list[str]:
    errs: list[str] = []
    if len(name) > ETSY_MAX_NAME_LEN:
        errs.append(f"filename '{name}' exceeds {ETSY_MAX_NAME_LEN} chars ({len(name)})")
    if not ETSY_NAME_RE.match(name):
        errs.append(f"filename '{name}' contains characters outside [a-zA-Z0-9._-]")
    return errs


def _render_print_guide_en(manifest: dict[str, Any]) -> str:
    geom = manifest["geometry"]
    ps = manifest["print_settings"]
    comp = manifest["compliance"]
    files = manifest["files"]
    bbox = geom.get("bbox_mm") or [0, 0, 0]

    lic_map = {
        "private_use": (
            "PRIVATE / PERSONAL USE ONLY. You may print this model for yourself or as a gift. "
            "Reselling, redistributing, remixing, or selling physical prints is prohibited without a separate license."
        ),
        "cc_by_nc": (
            "Creative Commons Attribution-NonCommercial (CC BY-NC). Non-commercial use only with attribution."
        ),
        "commercial_membership": (
            "Commercial printing rights require an active commercial membership/license from the creator."
        ),
    }

    lines = [
        f"{manifest['working_title']}",
        "=" * len(manifest["working_title"]),
        "",
        "1. MODEL DIMENSIONS & FILES",
        f"- Dimensions (W x D x H): {bbox[0]:.1f} x {bbox[1]:.1f} x {bbox[2]:.1f} mm",
        f"- Parts: {geom.get('part_count', 1)} | Watertight: {'Yes' if geom.get('watertight') else 'Check in slicer'}",
        f"- Universal STL: {Path(files['stl']).name} (oriented upright on build plate at Z=0, scalable in any slicer)",
    ]
    if files.get("threemf"):
        slicer_origin = files.get("slicer_origin") or "slicer"
        lines.append(f"- 3MF Project: {Path(files['threemf']).name} (prepared in {slicer_origin})")

    lines.extend([
        "",
        "2. RECOMMENDED PRINT SETTINGS",
        f"- Reference Printer / Nozzle: {ps.get('printer_ref') or '0.4 mm FDM nozzle'}",
        f"- Material: {ps.get('material') or 'PLA'}",
        f"- Layer Height: {ps.get('layer_height_mm') or 0.16} mm (Initial Layer: {ps.get('initial_layer_mm') or 0.20} mm)",
        f"- Wall Loops: {ps.get('wall_loops') or 2}",
        f"- Infill: {ps.get('infill_percent') if ps.get('infill_percent') is not None else 12}% ({ps.get('infill_pattern') or 'lightning / gyroid'})",
    ])
    if ps.get("supports_required") is True:
        sup_bits = [x for x in [ps.get("support_type"), ps.get("support_style")] if x]
        ang = f", threshold {ps['support_angle_deg']} deg" if ps.get("support_angle_deg") is not None else ""
        lines.append(f"- Supports: Required ({', '.join(sup_bits) or 'tree'}{ang})")
    elif ps.get("supports_required") is False:
        lines.append("- Supports: Not required")
    if ps.get("brim_required") is True:
        lines.append("- Brim: Recommended (outer brim)")
    elif ps.get("brim_required") is False:
        lines.append("- Brim: Not required (enable outer brim if bed adhesion is low)")
    if ps.get("seam_position"):
        lines.append(f"- Seam Position: {ps['seam_position']}")
    if ps.get("estimated_print_time_min") is not None or ps.get("estimated_filament_g") is not None:
        t_min = ps.get("estimated_print_time_min")
        t_txt = f"{t_min // 60}h {t_min % 60:02d}m" if isinstance(t_min, int) else "n/a"
        g_txt = f"{ps['estimated_filament_g']:.1f} g" if isinstance(ps.get("estimated_filament_g"), (int, float)) else "n/a"
        lines.append(f"- Reference Estimate: ~{t_txt}, ~{g_txt} filament")

    lines.extend([
        "",
        "3. COLOR, ASSEMBLY & FINISHING",
        f"- Color Mode: {ps.get('color_mode') or 'monocolor'}",
        f"- Extra Hardware / Finishing: {ps.get('extra_finishing') or 'none'}",
    ])
    if ps.get("color_mode") == "hand_painted_in_photos":
        lines.append("- Note: Model files are single-color; painted accents shown in photos were applied by hand after printing.")

    if comp.get("ai_used_geometry"):
        tools = ", ".join(comp.get("ai_tools") or []) or "AI 3D generation tools"
        hw = comp.get("human_work_summary") or "Manual mesh cleanup, orientation, DfAM checks, and print preparation."
        lines.extend([
            "",
            "4. CREATION DISCLOSURE",
            f"- Geometry was created with AI assistance ({tools}) and manually refined for 3D printing.",
            f"- Human refinement: {hw}",
        ])
        lic_section = "5. LICENSE"
    else:
        lic_section = "4. LICENSE"

    lines.extend([
        "",
        lic_section,
        f"- {lic_map.get(comp.get('license') or 'private_use', lic_map['private_use'])}",
        "",
    ])
    return "\n".join(lines)


def _compute_portal_readiness(manifest: dict[str, Any], etsy_issues: list[str]) -> dict[str, Any]:
    files = manifest["files"]
    media = manifest["media"]
    comp = manifest["compliance"]
    ps = manifest["print_settings"]

    ai_geom = bool(comp.get("ai_used_geometry"))
    rating = comp.get("content_rating") or "sfw"
    has_real_photos = bool(media.get("has_real_print_photos"))
    privacy_ok = bool(media.get("privacy_checked"))
    hand_painted_note = (
        ps.get("color_mode") == "hand_painted_in_photos"
        or comp.get("photos_match_file") == "hand_painted_note_required"
    )

    mw_blockers: list[str] = []
    if not has_real_photos:
        mw_blockers.append("real_print_photos required before publishing on MakerWorld")
    if not privacy_ok:
        mw_blockers.append("confirm privacy_checked on real photos before upload")
    if rating == "nsfw_explicit":
        mw_blockers.append("nsfw_explicit content is not allowed on MakerWorld")
    mw_exclusive_ok = (
        (not ai_geom)
        and comp.get("distribution_mode") == "makerworld_exclusive"
        and rating == "sfw"
    )
    if comp.get("distribution_mode") == "makerworld_exclusive" and ai_geom:
        mw_blockers.append("ai_used_geometry=true excludes MakerWorld Exclusive Program; use Standard (multi_platform)")

    etsy_blockers = list(etsy_issues)
    if rating == "nsfw_explicit":
        etsy_blockers.append("nsfw_explicit content violates Etsy policy")
    if rating == "artistic_sensual" and not media.get("cover_image_etsy_safe"):
        etsy_blockers.append("censored cover_image_etsy_safe required for artistic_sensual listing on Etsy")
    if not privacy_ok and has_real_photos:
        etsy_blockers.append("confirm privacy_checked on real photos")

    cults_warnings: list[str] = []
    if ai_geom:
        cults_warnings.append("enable mandatory 'Made with AI' flag")
    if hand_painted_note:
        cults_warnings.append("state clearly that file is monocolor and painted accents are hand-painted")

    printables_warnings: list[str] = []
    if ai_geom:
        printables_warnings.append("enable mandatory AI tag")
    if hand_painted_note:
        printables_warnings.append("add explicit hand-painted note in description")

    return {
        "makerworld": {
            "ready": len(mw_blockers) == 0,
            "program": "exclusive" if mw_exclusive_ok else "standard",
            "upload_mode": "print_profile" if files.get("makerworld_print_profile_compatible") else "raw_model_files",
            "aigc_flag_required": ai_geom,
            "hand_painted_note_required": hand_painted_note,
            "blockers": mw_blockers,
        },
        "cults3d": {
            "ready": True,
            "made_with_ai_flag_required": ai_geom,
            "reminders": cults_warnings + ["rename cover image with English SEO keywords before upload"],
        },
        "printables": {
            "ready": True,
            "ai_tag_required": ai_geom,
            "reminders": printables_warnings,
        },
        "etsy": {
            "ready": len(etsy_blockers) == 0,
            "compliant_20mb": bool(files.get("etsy_compliant_20mb")),
            "censored_cover_required": rating == "artistic_sensual",
            "ai_and_human_work_disclosure_required": ai_geom,
            "blockers": etsy_blockers,
        },
    }


def _collect_missing_fields(manifest: dict[str, Any]) -> list[str]:
    missing: list[str] = []
    ps = manifest["print_settings"]
    media = manifest["media"]
    comp = manifest["compliance"]
    if ps.get("estimated_print_time_min") is None:
        missing.append("print_settings.estimated_print_time_min")
    if ps.get("estimated_filament_g") is None:
        missing.append("print_settings.estimated_filament_g")
    if not media.get("cover_image"):
        missing.append("media.cover_image")
    if media.get("has_real_print_photos") and not media.get("real_print_photos"):
        missing.append("media.real_print_photos")
    if not media.get("privacy_checked"):
        missing.append("media.privacy_checked")
    if comp.get("origin_type") is None:
        missing.append("compliance.origin_type")
    if comp.get("ai_used_geometry") is None:
        missing.append("compliance.ai_used_geometry")
    elif comp.get("ai_used_geometry") and not comp.get("ai_tools"):
        missing.append("compliance.ai_tools")
    if not comp.get("human_work_summary"):
        missing.append("compliance.human_work_summary")
    return missing


def build_publish_pack(
    src: Path,
    out_dir: Path,
    *,
    slug: str | None = None,
    working_title: str | None = None,
    category: str = "decorative",
    gcode_path: Path | None = None,
    extra_files: list[Path] | None = None,
    color_mode: str | None = None,
    extra_finishing: str | None = None,
    origin_type: str | None = None,
    ai_used_geometry: bool | None = None,
    ai_used_images: bool = False,
    ai_tools: list[str] | None = None,
    human_work_summary: str | None = None,
    photos_match_file: str | None = None,
    content_rating: str = "sfw",
    ip_status: str = "original",
    license_id: str = "private_use",
    distribution_mode: str = "multi_platform",
    real_photos: list[Path] | None = None,
    cover_image: Path | None = None,
    cover_image_etsy_safe: Path | None = None,
    privacy_checked: bool = False,
    generate_renders: bool = True,
    render_size: str = "1024,1024",
    etsy_auto_qem: bool = False,
    etsy_target_faces: int | None = None,
    bundle_zip: Path | None = None,
    profile: PrinterProfile | None = None,
) -> dict[str, Any]:
    from u1tools.dfam import validate_mesh
    from u1tools.gcode_check import validate_gcode_file
    from u1tools.mesh import load_mesh
    from u1tools.preview import render_views

    src = src.resolve()
    if not src.is_file():
        return {"ok": False, "tool": "u1-publish-pack", "error": f"input file not found: {src}"}

    if profile is None:
        profile, _, _ = load_profile()

    model_slug = sanitize_slug(slug or src.stem)
    out_dir = out_dir.resolve()
    file_3d_dir = out_dir / "file_3d"
    etsy_dir = out_dir / "etsy_pack"
    renders_dir = out_dir / "media" / "renders"
    photos_dir = out_dir / "media" / "real_photos"
    file_3d_dir.mkdir(parents=True, exist_ok=True)
    etsy_dir.mkdir(parents=True, exist_ok=True)
    renders_dir.mkdir(parents=True, exist_ok=True)

    # 1. Inspect 3MF metadata when available.
    meta_3mf = inspect_3mf_metadata(src)
    title = working_title or meta_3mf.get("title") or model_slug.replace("-", " ").title()

    # 2. Load geometry, ground to Z=0 (and center XY on origin for universal slicer drop-in), export binary STL.
    try:
        mesh = load_mesh(src)
    except Exception as exc:
        return {"ok": False, "tool": "u1-publish-pack", "error": f"cannot load geometry: {exc}"}

    bounds = mesh.bounds
    cx = float((bounds[0][0] + bounds[1][0]) * 0.5)
    cy = float((bounds[0][1] + bounds[1][1]) * 0.5)
    min_z = float(bounds[0][2])
    mesh_stl = mesh.copy()
    mesh_stl.apply_translation([-cx, -cy, -min_z])

    stl_path = file_3d_dir / f"{model_slug}.stl"
    mesh_stl.export(stl_path, file_type="stl")

    threemf_out: Path | None = None
    if src.suffix.lower() == ".3mf":
        threemf_out = file_3d_dir / f"{model_slug}.3mf"
        shutil.copy2(src, threemf_out)

    copied_extras: list[str] = []
    for ef in extra_files or []:
        ef = ef.resolve()
        if ef.is_file():
            safe_ext = ef.suffix.lower()
            dst = file_3d_dir / f"{sanitize_slug(ef.stem)}{safe_ext}"
            shutil.copy2(ef, dst)
            copied_extras.append(dst.relative_to(out_dir).as_posix())

    # 3. Deterministic DfAM & mesh metrics on the universal Z=0 STL.
    dfam_res = validate_mesh(stl_path, profile=profile)
    topo_codes = {"not_watertight", "bad_winding", "non_positive_volume"}
    all_issues = list(dfam_res.get("issues") or [])
    mesh_topo_errors = [i for i in all_issues if i.get("code") in topo_codes]
    dfam_warnings = [i for i in all_issues if i.get("code") not in topo_codes]
    part_count = max(1, len(mesh_stl.split(only_watertight=False, repair=False)))
    extents = dfam_res.get("extents_mm") or [round(float(x), 2) for x in mesh_stl.extents]

    # 4. G-code estimates (explicit --gcode or embedded inside .gcode.3mf).
    gcode_res: dict[str, Any] | None = None
    gcode_src = gcode_path.resolve() if gcode_path is not None else (src if meta_3mf["has_embedded_gcode"] else None)
    if gcode_src is not None and gcode_src.is_file():
        gcode_res = validate_gcode_file(gcode_src, profile=profile)

    ps_3mf = dict(meta_3mf.get("print_settings") or {})
    est_time_min: int | None = None
    est_filament_g: float | None = None
    filament_per_tool: list[float] = []
    if gcode_res and gcode_res.get("metadata"):
        gm = gcode_res["metadata"]
        if gm.get("estimated_time_seconds") is not None:
            est_time_min = int(round(gm["estimated_time_seconds"] / 60.0))
        if gm.get("filament_used_g") is not None:
            est_filament_g = round(float(gm["filament_used_g"]), 2)
        filament_per_tool = list(gm.get("filament_used_g_per_tool") or [])
        if not ps_3mf.get("layer_height_mm") and gm.get("layer_height_mm") is not None:
            ps_3mf["layer_height_mm"] = gm["layer_height_mm"]
        if not ps_3mf.get("material") and gm.get("filament_types"):
            ps_3mf["material"] = gm["filament_types"][0]
        if not ps_3mf.get("printer_ref") and gm.get("printer_settings_id"):
            ps_3mf["printer_ref"] = gm["printer_settings_id"]

    # Auto-infer color_mode when not specified.
    if color_mode is None:
        if meta_3mf["paint_color_triangles"] > 0 or len(meta_3mf["distinct_extruders"]) > 1:
            color_mode = "multicolor_3mf"
        elif part_count > 1:
            color_mode = "multi_part_color"
        else:
            color_mode = "monocolor"

    if photos_match_file is None:
        photos_match_file = "hand_painted_note_required" if color_mode == "hand_painted_in_photos" else "exact"

    # 5. Media: multi-angle CPU renders + embedded slicer thumbnail + user photos.
    render_rel_paths: list[str] = []
    if generate_renders:
        raw_views = [v for v, _ in _RENDER_VIEW_MAP]
        prev = render_views(stl_path, renders_dir, raw_views, size=render_size)
        rendered_images: dict[str, str] = dict(prev.get("images") or {})
        missing_views = [v for v in raw_views if v not in rendered_images]
        if missing_views:
            for fallback_size in ("480,480", "320,320"):
                if not missing_views:
                    break
                retry = render_views(stl_path, renders_dir, missing_views, size=fallback_size)
                rendered_images.update(retry.get("images") or {})
                missing_views = [v for v in missing_views if v not in rendered_images]
        for raw_name, pub_name in _RENDER_VIEW_MAP:
            gen_str = rendered_images.get(raw_name)
            if not gen_str:
                continue
            gen = Path(gen_str)
            target = renders_dir / f"{model_slug}_{pub_name}.png"
            if gen.is_file():
                if gen.resolve() != target.resolve():
                    if target.exists():
                        target.unlink()
                    gen.rename(target)
                render_rel_paths.append(target.relative_to(out_dir).as_posix())

    if meta_3mf["has_plate_thumbnail"] and src.suffix.lower() == ".3mf":
        with zipfile.ZipFile(src, "r") as z:
            thumb_dst = renders_dir / f"{model_slug}_slicer_preview.png"
            thumb_dst.write_bytes(z.read("Metadata/plate_1.png"))
            render_rel_paths.append(thumb_dst.relative_to(out_dir).as_posix())

    copied_photos: list[str] = []
    if real_photos:
        photos_dir.mkdir(parents=True, exist_ok=True)
        for idx, p in enumerate(real_photos, start=1):
            p = p.resolve()
            if p.is_file():
                dst = photos_dir / f"{model_slug}_print_{idx:02d}{p.suffix.lower()}"
                shutil.copy2(p, dst)
                copied_photos.append(dst.relative_to(out_dir).as_posix())

    cover_rel: str | None = None
    if cover_image is not None and cover_image.resolve().is_file():
        c = cover_image.resolve()
        dst = out_dir / "media" / f"{model_slug}_cover{c.suffix.lower()}"
        shutil.copy2(c, dst)
        cover_rel = dst.relative_to(out_dir).as_posix()
    elif copied_photos:
        cover_rel = copied_photos[0]
    elif render_rel_paths:
        cover_rel = render_rel_paths[0]

    cover_etsy_rel: str | None = None
    if cover_image_etsy_safe is not None and cover_image_etsy_safe.resolve().is_file():
        ce = cover_image_etsy_safe.resolve()
        dst = out_dir / "media" / f"{model_slug}_cover_etsy{ce.suffix.lower()}"
        shutil.copy2(ce, dst)
        cover_etsy_rel = dst.relative_to(out_dir).as_posix()
    elif content_rating == "sfw":
        cover_etsy_rel = cover_rel

    # 6. Build Etsy pack (drag-and-drop upload dir, no duplicate zip) & verify <=20 MB, <=5 files, <=70 chars.
    etsy_issues: list[str] = []
    etsy_stl_zip = etsy_dir / f"{model_slug}-etsy.zip"
    stl_mb = _file_mb(stl_path)
    etsy_zip_mb_out: float | None = None
    etsy_zip_rel: str | None = None
    etsy_qem_used = False
    etsy_qem_faces: int | None = None

    if stl_mb > ETSY_SAFE_TARGET_MB:
        etsy_zip_mb = _zip_single_file(stl_path, etsy_stl_zip, arcname=stl_path.name)
        if etsy_zip_mb > ETSY_SAFE_TARGET_MB and (etsy_auto_qem or etsy_target_faces is not None):
            from u1tools import trellis

            qem_bin = trellis.post_replay_binary(trellis.binary(repo_root() / ".venv-ai3d"))
            if qem_bin is not None:
                cur_faces = int(len(mesh_stl.faces))
                if etsy_target_faces is not None:
                    attempts = [max(10_000, int(etsy_target_faces))]
                else:
                    first_ratio = min(0.85, (ETSY_SAFE_TARGET_MB - 1.3) / max(etsy_zip_mb, 0.1))
                    attempts = [max(50_000, int(math.floor(cur_faces * first_ratio)))]
                qem_stl_tmp = out_dir / ".tmp_etsy_qem.stl"
                try:
                    for attempt_idx in range(2):
                        target_faces = attempts[attempt_idx]
                        qem_mesh = trellis.decimate_qem_obj(mesh_stl, qem_bin, target_faces)
                        if not (qem_mesh.is_watertight or not mesh_stl.is_watertight):
                            etsy_issues.append("QEM-decimated mesh lost watertightness; kept original STL zip")
                            break
                        qem_mesh.export(qem_stl_tmp, file_type="stl")
                        cand_mb = _zip_single_file(qem_stl_tmp, etsy_stl_zip, arcname=f"{model_slug}.stl")
                        etsy_zip_mb = cand_mb
                        etsy_qem_used = True
                        etsy_qem_faces = int(len(qem_mesh.faces))
                        if cand_mb <= ETSY_SAFE_TARGET_MB or etsy_target_faces is not None or attempt_idx == 1:
                            break
                        # Second tightened pass if first QEM estimate stayed slightly above 19.5 MB.
                        next_ratio = min(0.90, (ETSY_SAFE_TARGET_MB - 1.5) / max(cand_mb, 0.1))
                        attempts.append(max(25_000, int(math.floor(etsy_qem_faces * next_ratio))))
                except Exception as exc:
                    etsy_issues.append(f"QEM optimization for Etsy failed: {exc}")
                finally:
                    if qem_stl_tmp.exists():
                        qem_stl_tmp.unlink()
            else:
                etsy_issues.append("post-replay QEM binary unavailable; install ai3d-local or supply a smaller mesh for Etsy")
        etsy_stl_entry = etsy_stl_zip
        etsy_zip_rel = etsy_stl_zip.relative_to(out_dir).as_posix()
        etsy_zip_mb_out = etsy_zip_mb
    else:
        etsy_stl_entry = etsy_dir / stl_path.name
        shutil.copy2(stl_path, etsy_stl_entry)

    # Populate etsy_pack/ with strictly compliant individual upload files.
    etsy_pack_files: list[dict[str, Any]] = [{
        "path": etsy_stl_entry.relative_to(out_dir).as_posix(),
        "name": etsy_stl_entry.name,
        "size_mb": _file_mb(etsy_stl_entry),
    }]

    if threemf_out is not None and threemf_out.is_file():
        tmf_mb = _file_mb(threemf_out)
        if tmf_mb <= ETSY_SAFE_TARGET_MB:
            etsy_tmf = etsy_dir / threemf_out.name
            shutil.copy2(threemf_out, etsy_tmf)
            etsy_pack_files.append({
                "path": etsy_tmf.relative_to(out_dir).as_posix(),
                "name": etsy_tmf.name,
                "size_mb": tmf_mb,
            })
        else:
            etsy_issues.append(f"{threemf_out.name} is {tmf_mb:.2f} MB (> {ETSY_SAFE_TARGET_MB} MB); omitted from etsy_pack/")

    # Build manifest (first pass before PRINT_GUIDE.txt so guide uses exact manifest fields).
    file_sizes_mb: dict[str, float] = {
        stl_path.relative_to(out_dir).as_posix(): stl_mb,
    }
    if etsy_zip_rel is not None and etsy_zip_mb_out is not None:
        file_sizes_mb[etsy_zip_rel] = etsy_zip_mb_out
    if threemf_out is not None and threemf_out.is_file():
        file_sizes_mb[threemf_out.relative_to(out_dir).as_posix()] = _file_mb(threemf_out)

    manifest: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "model_slug": model_slug,
        "working_title": title,
        "category": category,
        "geometry": {
            "bbox_mm": [round(float(x), 2) for x in extents],
            "triangles": int(len(mesh_stl.faces)),
            "vertices": int(len(mesh_stl.vertices)),
            "watertight": bool(dfam_res.get("watertight", mesh_stl.is_watertight)),
            "mesh_errors": len(mesh_topo_errors),
            "min_wall_mm": dfam_res.get("min_wall_mm"),
            "dfam_warnings": [w.get("code") for w in dfam_warnings],
            "bed_contact_area_mm2": dfam_res.get("bed_contact_area_mm2"),
            "part_count": part_count,
        },
        "files": {
            "stl": stl_path.relative_to(out_dir).as_posix(),
            "threemf": threemf_out.relative_to(out_dir).as_posix() if threemf_out else None,
            "extra_files": copied_extras,
            "etsy_zip": etsy_zip_rel,
            "etsy_zip_mb": etsy_zip_mb_out,
            "etsy_qem_optimized": etsy_qem_used,
            "etsy_qem_triangles": etsy_qem_faces,
            "etsy_compliant_20mb": False,  # updated after PRINT_GUIDE.txt & checks
            "etsy_pack_files": etsy_pack_files,
            "print_guide": "file_3d/PRINT_GUIDE.txt",
            "file_sizes_mb": file_sizes_mb,
            "slicer_origin": meta_3mf["slicer_origin"],
            "makerworld_print_profile_compatible": bool(meta_3mf["makerworld_print_profile_compatible"]),
        },
        "print_settings": {
            "printer_ref": ps_3mf.get("printer_ref") or f"{profile.name} ({profile.nozzle_mm:g} mm)",
            "material": ps_3mf.get("material") or "PLA",
            "layer_height_mm": ps_3mf.get("layer_height_mm"),
            "initial_layer_mm": ps_3mf.get("initial_layer_mm"),
            "wall_loops": ps_3mf.get("wall_loops"),
            "infill_percent": ps_3mf.get("infill_percent"),
            "infill_pattern": ps_3mf.get("infill_pattern"),
            "supports_required": (
                ps_3mf["supports_required"]
                if ps_3mf.get("supports_required") is not None
                else bool((dfam_res.get("overhang") or {}).get("needs_supports"))
            ),
            "support_type": ps_3mf.get("support_type"),
            "support_style": ps_3mf.get("support_style"),
            "support_angle_deg": ps_3mf.get("support_angle_deg"),
            "brim_required": ps_3mf.get("brim_required"),
            "seam_position": ps_3mf.get("seam_position"),
            "estimated_print_time_min": est_time_min,
            "estimated_filament_g": est_filament_g,
            "estimated_filament_g_per_tool": filament_per_tool,
            "color_mode": color_mode,
            "extra_finishing": extra_finishing or "none",
        },
        "media": {
            "has_real_print_photos": len(copied_photos) > 0,
            "cover_image": cover_rel,
            "cover_image_etsy_safe": cover_etsy_rel,
            "real_print_photos": copied_photos,
            "renders": render_rel_paths,
            "privacy_checked": bool(privacy_checked),
        },
        "compliance": {
            "origin_type": origin_type,
            "ai_used_geometry": ai_used_geometry,
            "ai_used_images": bool(ai_used_images),
            "ai_tools": list(ai_tools or []),
            "human_work_summary": human_work_summary,
            "photos_match_file": photos_match_file,
            "content_rating": content_rating,
            "ip_status": ip_status,
            "license": license_id,
            "distribution_mode": distribution_mode,
        },
    }

    # 7. Write PRINT_GUIDE.txt (in file_3d/ and etsy_pack/).
    guide_text = _render_print_guide_en(manifest)
    guide_path = file_3d_dir / "PRINT_GUIDE.txt"
    guide_path.write_text(guide_text, encoding="utf-8")
    etsy_guide = etsy_dir / "PRINT_GUIDE.txt"
    etsy_guide.write_text(guide_text, encoding="utf-8")
    etsy_pack_files.append({
        "path": etsy_guide.relative_to(out_dir).as_posix(),
        "name": etsy_guide.name,
        "size_mb": _file_mb(etsy_guide),
    })
    file_sizes_mb[guide_path.relative_to(out_dir).as_posix()] = _file_mb(guide_path)

    # Validate Etsy pack rules strictly.
    if len(etsy_pack_files) > ETSY_MAX_FILES:
        etsy_issues.append(f"etsy_pack has {len(etsy_pack_files)} files (max {ETSY_MAX_FILES})")
    for entry in etsy_pack_files:
        etsy_issues.extend(_validate_etsy_filename(entry["name"]))
        if entry["size_mb"] > ETSY_HARD_LIMIT_MB:
            etsy_issues.append(
                f"{entry['name']} is {entry['size_mb']:.2f} MB (> {ETSY_HARD_LIMIT_MB:.0f} MB Etsy limit); "
                "re-run with --etsy-auto-qem or provide a decimated STL"
            )
    manifest["files"]["etsy_compliant_20mb"] = len(etsy_issues) == 0

    portal_readiness = _compute_portal_readiness(manifest, etsy_issues)
    missing_fields = _collect_missing_fields(manifest)
    manifest["portal_readiness"] = portal_readiness
    manifest["missing_fields"] = missing_fields

    manifest_path = out_dir / "publish_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # 8. Optional complete bundle archive (.zip) for handoff/download.
    bundle_out: str | None = None
    bundle_mb: float | None = None
    if bundle_zip is not None:
        bz = bundle_zip.resolve()
        bz.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(bz, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for item in sorted(out_dir.rglob("*")):
                if item.is_file():
                    z.write(item, arcname=f"{model_slug}/{item.relative_to(out_dir).as_posix()}")
        bundle_out = str(bz)
        bundle_mb = _file_mb(bz)

    return {
        "ok": True,
        "tool": "u1-publish-pack",
        "out_dir": str(out_dir),
        "manifest": str(manifest_path),
        "print_guide": str(guide_path),
        "bundle_zip": bundle_out,
        "bundle_zip_mb": bundle_mb,
        "etsy_compliant_20mb": manifest["files"]["etsy_compliant_20mb"],
        "etsy_issues": etsy_issues,
        "portal_readiness": portal_readiness,
        "missing_fields": missing_fields,
        "summary": {
            "model_slug": model_slug,
            "bbox_mm": manifest["geometry"]["bbox_mm"],
            "triangles": manifest["geometry"]["triangles"],
            "watertight": manifest["geometry"]["watertight"],
            "stl_mb": stl_mb,
            "etsy_zip_mb": etsy_zip_mb_out,
            "slicer_origin": meta_3mf["slicer_origin"],
            "estimated_print_time_min": est_time_min,
            "estimated_filament_g": est_filament_g,
        },
    }


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    p = argparse.ArgumentParser(
        prog="u1 publish-pack",
        description="Assemble a standardized Marketplace Publish Pack (STL/3MF/Etsy<=20MB, PRINT_GUIDE.txt, renders, publish_manifest.json)",
    )
    p.add_argument("input", type=Path, help="Input .3mf, .stl, .obj, or .glb model")
    p.add_argument("-d", "--out-dir", type=Path, required=True, help="Output directory for the publish pack")
    p.add_argument("--slug", default=None, help="URL/file-safe model slug (ASCII [a-z0-9-])")
    p.add_argument("--title", default=None, help="Working English title for the model")
    p.add_argument("--category", default="decorative", choices=["decorative", "functional", "art", "miniature", "gadget", "other"])
    p.add_argument("--gcode", type=Path, default=None, help="Optional sliced .gcode or .gcode.3mf for exact time/gram estimates")
    p.add_argument("--extra-file", action="append", type=Path, default=[], help="Optional extra source file (.step, .scad, alt .3mf)")
    p.add_argument("--color-mode", default=None, choices=["monocolor", "multicolor_3mf", "multi_part_color", "hand_painted_in_photos"])
    p.add_argument("--extra-finishing", default=None, help="Extra hardware or finishing note (e.g. 'hand-painted gold accents')")
    p.add_argument("--origin-type", default=None, choices=["cad_parametric", "manual_sculpt", "ai_assisted", "ai_generated_refined"])
    ai_grp = p.add_mutually_exclusive_group()
    ai_grp.add_argument("--ai-geometry", dest="ai_used_geometry", action="store_true", default=None)
    ai_grp.add_argument("--no-ai-geometry", dest="ai_used_geometry", action="store_false")
    p.add_argument("--ai-images", action="store_true", default=False)
    p.add_argument("--ai-tool", action="append", default=[], help="AI tool used (repeatable, e.g. --ai-tool Rodin)")
    p.add_argument("--human-work", default=None, help="Summary of human modeling/cleanup/DfAM work")
    p.add_argument("--photos-match", default=None, choices=["exact", "hand_painted_note_required", "different_scale_note_required"])
    p.add_argument("--content-rating", default="sfw", choices=["sfw", "artistic_sensual", "nsfw_explicit"])
    p.add_argument("--ip-status", default="original", choices=["original", "public_domain", "needs_review"])
    p.add_argument("--license", dest="license_id", default="private_use", choices=["private_use", "cc_by_nc", "commercial_membership"])
    p.add_argument("--distribution", default="multi_platform", choices=["multi_platform", "makerworld_exclusive"])
    p.add_argument("--photo", action="append", type=Path, default=[], help="Real printed photo path (repeatable)")
    p.add_argument("--cover", type=Path, default=None, help="Main cover image path")
    p.add_argument("--cover-etsy", type=Path, default=None, help="Etsy-safe/censored cover image path")
    p.add_argument("--privacy-checked", action="store_true", default=False, help="Mark photos as visually verified for privacy")
    p.add_argument("--no-renders", action="store_true", default=False, help="Skip generating multi-angle CPU renders")
    p.add_argument("--render-size", default="1024,1024", help="Render resolution W,H (default 1024,1024)")
    p.add_argument("--etsy-auto-qem", action="store_true", default=False, help="Auto-optimize Etsy STL via post-replay QEM if > 19.5 MB")
    p.add_argument("--etsy-target-faces", type=int, default=None, help="Explicit QEM face count target for Etsy STL")
    p.add_argument("--bundle-zip", type=Path, default=None, help="Optional output .zip archive of the entire publish pack")
    p.add_argument("--profile", type=Path, default=None, help="Explicit printer profile JSON path")
    args = p.parse_args(argv)

    profile, _, _ = load_profile(explicit_path=args.profile)
    res = build_publish_pack(
        args.input,
        args.out_dir,
        slug=args.slug,
        working_title=args.title,
        category=args.category,
        gcode_path=args.gcode,
        extra_files=args.extra_file,
        color_mode=args.color_mode,
        extra_finishing=args.extra_finishing,
        origin_type=args.origin_type,
        ai_used_geometry=args.ai_used_geometry,
        ai_used_images=args.ai_images,
        ai_tools=args.ai_tool,
        human_work_summary=args.human_work,
        photos_match_file=args.photos_match,
        content_rating=args.content_rating,
        ip_status=args.ip_status,
        license_id=args.license_id,
        distribution_mode=args.distribution,
        real_photos=args.photo,
        cover_image=args.cover,
        cover_image_etsy_safe=args.cover_etsy,
        privacy_checked=args.privacy_checked,
        generate_renders=not args.no_renders,
        render_size=args.render_size,
        etsy_auto_qem=args.etsy_auto_qem,
        etsy_target_faces=args.etsy_target_faces,
        bundle_zip=args.bundle_zip,
        profile=profile,
    )
    return emit(res)
