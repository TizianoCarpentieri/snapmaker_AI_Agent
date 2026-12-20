from __future__ import annotations

import argparse
import re
import zipfile
from pathlib import Path
from typing import Any

from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root
from u1tools.profile import PrinterProfile, load_profile

_NAN_RE = re.compile(r"\b[XYZEF]\s*[-+]?(?:nan|inf)\b", re.IGNORECASE)
_TEMP_NOZZLE_RE = re.compile(r"^\s*M10[49]\b.*?\bS\s*([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
_TEMP_BED_RE = re.compile(r"^\s*M1[49]0\b.*?\bS\s*([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
_TOOL_CMD_RE = re.compile(r"^\s*T(\d+)\b")
_MOVE_CMD_RE = re.compile(r"^\s*G0*[0123]\b(.*)$")
_AXIS_RE = re.compile(r"\b([XYZE])\s*([-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+))")
_DURATION_TOKEN_RE = re.compile(r"(\d+)\s*([dhms])", re.IGNORECASE)


def extract_gcode_from_3mf(path: Path, out_gcode: Path | None = None) -> tuple[str | None, str | None]:
    """Extract G-code text from a .gcode.3mf archive; optionally save to out_gcode."""
    with zipfile.ZipFile(path, "r") as z:
        gcode_members = sorted(
            n for n in z.namelist() if n.lower().endswith((".gcode", ".gco", ".g"))
        )
        if not gcode_members:
            return None, None
        # Prefer Metadata/plate_1.gcode if present.
        chosen = next((m for m in gcode_members if "plate_1" in m.lower()), gcode_members[0])
        text = z.read(chosen).decode("utf-8", errors="replace")
    if out_gcode is not None:
        out_gcode.parent.mkdir(parents=True, exist_ok=True)
        out_gcode.write_text(text, encoding="utf-8")
    return text, chosen


def _parse_duration_seconds(raw: str) -> int | None:
    tokens = _DURATION_TOKEN_RE.findall(raw)
    if not tokens:
        return None
    mult = {"d": 86400, "h": 3600, "m": 60, "s": 1}
    total = 0
    for val, unit in tokens:
        total += int(val) * mult[unit.lower()]
    return total


def format_duration_it(seconds: int | None) -> str | None:
    if seconds is None:
        return None
    if seconds < 60:
        return f"{seconds} s"
    mins = round(seconds / 60)
    if mins < 60:
        return f"{mins} min"
    hours, rem = divmod(mins, 60)
    return f"{hours} h {rem} min" if rem else f"{hours} h"


def _parse_float_list(raw: str) -> list[float]:
    out: list[float] = []
    for tok in re.split(r"[;,\s]+", raw.strip()):
        if not tok:
            continue
        try:
            out.append(float(tok))
        except ValueError:
            continue
    return out


def _parse_str_list(raw: str) -> list[str]:
    return [tok.strip().strip('"').strip("'") for tok in re.split(r"[;,]+", raw.strip()) if tok.strip()]


def validate_gcode_text(
    text: str,
    *,
    profile: PrinterProfile | None = None,
    source_label: str = "<gcode>",
) -> dict[str, Any]:
    if profile is None:
        profile, _, _ = load_profile()

    issues: list[dict[str, Any]] = []
    meta: dict[str, Any] = {
        "printer_settings_id": None,
        "gcode_flavor": None,
        "layer_height_mm": None,
        "total_layers": None,
        "estimated_time_seconds": None,
        "estimated_time_str": None,
        "filament_used_g": None,
        "filament_used_g_per_tool": [],
        "filament_used_mm": None,
        "filament_types": [],
        "filament_densities": [],
        "nozzle_diameters": [],
    }

    max_nozzle_cmd = 0.0
    max_bed_cmd = 0.0
    used_tools: list[int] = []
    nan_lines: list[int] = []
    macros_seen: set[str] = set()

    abs_xyz = True
    abs_e = True
    cur_x = 0.0
    cur_y = 0.0
    cur_z = 0.0
    cur_e = 0.0
    ext_min = [float("inf"), float("inf"), float("inf")]
    ext_max = [float("-inf"), float("-inf"), float("-inf")]
    has_extrusion_move = False

    required_macros_upper = {m.upper() for m in profile.required_start_macros}

    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue

        if stripped.startswith(";"):
            comment = stripped.lstrip(";").strip()
            low = comment.lower()

            if "=" in comment:
                k, _, v = comment.partition("=")
                key = k.strip().lower()
                val = v.strip()
                if key == "printer_settings_id":
                    meta["printer_settings_id"] = val.strip('"')
                elif key == "gcode_flavor":
                    meta["gcode_flavor"] = val.strip('"').lower()
                elif key == "layer_height":
                    vals = _parse_float_list(val)
                    if vals:
                        meta["layer_height_mm"] = vals[0]
                elif key == "filament_type":
                    meta["filament_types"] = _parse_str_list(val)
                elif key == "filament_density":
                    meta["filament_densities"] = _parse_float_list(val)
                elif key == "nozzle_diameter":
                    meta["nozzle_diameters"] = _parse_float_list(val)
                elif key in {"total filament weight [g]", "total filament used [g]"}:
                    vals = _parse_float_list(val)
                    if vals:
                        meta["filament_used_g"] = round(sum(vals), 2)
                elif key == "filament used [g]":
                    vals = _parse_float_list(val)
                    if vals:
                        meta["filament_used_g_per_tool"] = [round(x, 2) for x in vals]
                        meta["filament_used_g"] = round(sum(vals), 2)
                elif key in {"filament used [mm]", "total filament length [mm]"}:
                    vals = _parse_float_list(val)
                    if vals:
                        meta["filament_used_mm"] = round(sum(vals), 1)
                elif key.startswith("estimated printing time"):
                    sec = _parse_duration_seconds(val)
                    if sec is not None and (meta["estimated_time_seconds"] is None or "normal" in key):
                        meta["estimated_time_seconds"] = sec
                        meta["estimated_time_str"] = format_duration_it(sec)
            elif ":" in comment:
                if "total estimated time:" in low:
                    part = comment.split("total estimated time:", 1)[1] if "total estimated time:" in comment else comment.lower().split("total estimated time:", 1)[1]
                    sec = _parse_duration_seconds(part)
                    if sec is not None:
                        meta["estimated_time_seconds"] = sec
                        meta["estimated_time_str"] = format_duration_it(sec)
                elif low.startswith("total layer number:") or low.startswith("total layers:"):
                    vals = _parse_float_list(comment.split(":", 1)[1])
                    if vals:
                        meta["total_layers"] = int(vals[0])
                elif low.startswith("filament_type:"):
                    meta["filament_types"] = _parse_str_list(comment.split(":", 1)[1])
            continue

        # Strip inline comment for executable G-code analysis
        code = stripped.split(";", 1)[0].strip()
        if not code:
            continue
        code_upper = code.upper()

        # Track required Klipper start macros
        first_token = code_upper.split()[0]
        if first_token in required_macros_upper:
            macros_seen.add(first_token)

        # NaN / Inf coordinate guard (critical U1 0003-0529-0000-0014 bug)
        if _NAN_RE.search(code):
            if len(nan_lines) < 5:
                nan_lines.append(lineno)

        # Temperature commands
        m_noz = _TEMP_NOZZLE_RE.match(code)
        if m_noz:
            t = float(m_noz.group(1))
            if t > max_nozzle_cmd:
                max_nozzle_cmd = t

        m_bed = _TEMP_BED_RE.match(code)
        if m_bed:
            t = float(m_bed.group(1))
            if t > max_bed_cmd:
                max_bed_cmd = t

        # Toolchanges
        m_tool = _TOOL_CMD_RE.match(code_upper)
        if m_tool:
            t_idx = int(m_tool.group(1))
            if t_idx not in used_tools:
                used_tools.append(t_idx)

        # Coordinate modes (G90/G91 affect XYZ only; M82/M83 control E mode in Klipper/Orca)
        if first_token == "G90":
            abs_xyz = True
        elif first_token == "G91":
            abs_xyz = False
        elif first_token == "M82":
            abs_e = True
        elif first_token == "M83":
            abs_e = False
        elif first_token == "G92":
            for axis, val_s in _AXIS_RE.findall(code_upper):
                if axis == "E":
                    cur_e = float(val_s)

        # Track extrusion bounding box
        m_move = _MOVE_CMD_RE.match(code_upper)
        if m_move:
            axes = {a: float(v) for a, v in _AXIS_RE.findall(m_move.group(1))}
            if abs_xyz:
                if "X" in axes:
                    cur_x = axes["X"]
                if "Y" in axes:
                    cur_y = axes["Y"]
                if "Z" in axes:
                    cur_z = axes["Z"]
            else:
                cur_x += axes.get("X", 0.0)
                cur_y += axes.get("Y", 0.0)
                cur_z += axes.get("Z", 0.0)
            extruding = False
            if "E" in axes:
                if abs_e:
                    if axes["E"] > cur_e + 1e-5:
                        extruding = True
                    cur_e = axes["E"]
                else:
                    if axes["E"] > 1e-5:
                        extruding = True
                    cur_e += axes["E"]
            if extruding and ("X" in axes or "Y" in axes):
                has_extrusion_move = True
                ext_min[0] = min(ext_min[0], cur_x)
                ext_min[1] = min(ext_min[1], cur_y)
                ext_min[2] = min(ext_min[2], cur_z)
                ext_max[0] = max(ext_max[0], cur_x)
                ext_max[1] = max(ext_max[1], cur_y)
                ext_max[2] = max(ext_max[2], cur_z)

    # Evaluate safety checks against active printer profile
    if nan_lines:
        issues.append(
            {
                "code": "nan_coordinate",
                "severity": "error",
                "detail": f"NaN/Inf coordinate detected on G-code line(s) {nan_lines} (risk of crash / U1 0003-0529).",
            }
        )

    if max_nozzle_cmd > profile.max_nozzle_temp:
        issues.append(
            {
                "code": "nozzle_temp_exceeded",
                "severity": "error",
                "detail": f"Commanded nozzle temp {max_nozzle_cmd:.0f} °C exceeds {profile.name} max {profile.max_nozzle_temp} °C.",
            }
        )

    if max_bed_cmd > profile.max_bed_temp:
        issues.append(
            {
                "code": "bed_temp_exceeded",
                "severity": "error",
                "detail": f"Commanded bed temp {max_bed_cmd:.0f} °C exceeds {profile.name} max {profile.max_bed_temp} °C.",
            }
        )

    bad_tools = [t for t in used_tools if t >= profile.extruders]
    if bad_tools or len(used_tools) > profile.extruders:
        issues.append(
            {
                "code": "extruder_limit_exceeded",
                "severity": "error",
                "detail": (
                    f"G-code uses tools {[f'T{t}' for t in used_tools]}, "
                    f"exceeding {profile.name} extruder count ({profile.extruders})."
                ),
            }
        )

    if any(d <= 0.0 for d in meta["filament_densities"]):
        issues.append(
            {
                "code": "zero_filament_density",
                "severity": "error",
                "detail": f"filament_density contains 0 ({meta['filament_densities']}); causes 'Unrecognized Gcode type' on Snapmaker U1.",
            }
        )

    if profile.gcode_flavor and meta["gcode_flavor"] and meta["gcode_flavor"] != profile.gcode_flavor.lower():
        issues.append(
            {
                "code": "flavor_mismatch",
                "severity": "error",
                "detail": f"G-code flavor is '{meta['gcode_flavor']}', expected '{profile.gcode_flavor}' for {profile.name}.",
            }
        )

    missing_macros = [m for m in profile.required_start_macros if m.upper() not in macros_seen]
    if missing_macros:
        issues.append(
            {
                "code": "missing_start_macro",
                "severity": "error",
                "detail": f"Missing required start macro(s) {missing_macros} for {profile.name}. Do not send bare G28/generic G-code.",
            }
        )

    if profile.expected_printer_id_contains and meta["printer_settings_id"]:
        if profile.expected_printer_id_contains.lower() not in meta["printer_settings_id"].lower():
            issues.append(
                {
                    "code": "printer_profile_mismatch",
                    "severity": "error",
                    "detail": (
                        f"printer_settings_id is '{meta['printer_settings_id']}', "
                        f"expected profile matching '{profile.expected_printer_id_contains}'."
                    ),
                }
            )

    if meta["nozzle_diameters"]:
        # Compare only diameters for actually used tools (or first diameter if no Tn seen)
        check_indices = used_tools if used_tools else [0]
        mismatched = []
        for idx in check_indices:
            if idx < len(meta["nozzle_diameters"]):
                d = meta["nozzle_diameters"][idx]
                if abs(d - profile.nozzle_mm) > 0.02:
                    mismatched.append((f"T{idx}", d))
        if mismatched:
            issues.append(
                {
                    "code": "nozzle_mismatch",
                    "severity": "error" if profile.vendor == "snapmaker" else "warning",
                    "detail": f"G-code nozzle diameter {mismatched} differs from active profile ({profile.nozzle_mm} mm).",
                }
            )

    bbox_out: dict[str, Any] | None = None
    if has_extrusion_move:
        bbox_out = {
            "min_mm": [round(ext_min[0], 2), round(ext_min[1], 2), round(ext_min[2], 2)],
            "max_mm": [round(ext_max[0], 2), round(ext_max[1], 2), round(ext_max[2], 2)],
        }
        # Allow 2.5 mm margin for Orca bed origin offset / purge line
        tol = 2.5
        if (
            ext_min[0] < -tol
            or ext_min[1] < -tol
            or ext_max[0] > profile.bed_mm[0] + tol
            or ext_max[1] > profile.bed_mm[1] + tol
            or ext_max[2] > profile.bed_mm[2] + tol
        ):
            issues.append(
                {
                    "code": "coords_out_of_bed",
                    "severity": "error",
                    "detail": (
                        f"Extrusion moves {bbox_out['min_mm']}..{bbox_out['max_mm']} mm "
                        f"exceed {profile.name} build volume {profile.bed_mm} mm."
                    ),
                }
            )

    errors = [i for i in issues if i["severity"] == "error"]
    ok = len(errors) == 0

    # Human-readable Italian summary
    parts_it: list[str] = []
    if meta["estimated_time_str"]:
        parts_it.append(f"Tempo stimato: {meta['estimated_time_str']}")
    if meta["filament_used_g"] is not None:
        mat_label = ""
        if meta["filament_types"]:
            active_mats = []
            for idx in (used_tools or [0]):
                if idx < len(meta["filament_types"]):
                    m = meta["filament_types"][idx]
                    if m not in active_mats:
                        active_mats.append(m)
            if active_mats:
                mat_label = " " + "/".join(active_mats)
        parts_it.append(f"Filamento: ~{meta['filament_used_g']:.1f} g{mat_label}")
    if meta["layer_height_mm"] is not None:
        parts_it.append(f"Layer: {meta['layer_height_mm']:.2f} mm")
    parts_it.append("Controlli sicurezza: OK" if ok else f"Controlli sicurezza: BLOCCATO ({len(errors)} errori)")
    summary_it = " · ".join(parts_it)

    return {
        "ok": ok,
        "tool": "u1-check-gcode",
        "src": source_label,
        "printer": profile.name,
        "summary_it": summary_it,
        "metadata": meta,
        "temperatures": {
            "max_nozzle_c": max_nozzle_cmd,
            "limit_nozzle_c": profile.max_nozzle_temp,
            "max_bed_c": max_bed_cmd,
            "limit_bed_c": profile.max_bed_temp,
        },
        "tools": {
            "used": [f"T{t}" for t in used_tools],
            "first": f"T{used_tools[0]}" if used_tools else None,
            "limit": profile.extruders,
        },
        "extrusion_bbox": bbox_out,
        "macros_seen": sorted(macros_seen),
        "issues": issues,
    }


def validate_gcode_file(path: Path, *, profile: PrinterProfile | None = None) -> dict[str, Any]:
    path = path.resolve()
    if not path.is_file():
        return {"ok": False, "tool": "u1-check-gcode", "error": f"file not found: {path}"}

    suffix = path.suffix.lower()
    if suffix == ".3mf":
        try:
            text, member = extract_gcode_from_3mf(path)
        except zipfile.BadZipFile:
            return {"ok": False, "tool": "u1-check-gcode", "error": f"invalid 3MF zip archive: {path}"}
        if text is None:
            return {
                "ok": False,
                "tool": "u1-check-gcode",
                "error": f"3MF file contains no sliced G-code: {path}",
                "hint": "Run `u1 slice` first or pass a .gcode / .gcode.3mf file.",
            }
        res = validate_gcode_text(text, profile=profile, source_label=f"{path}::{member}")
        res["gcode_member"] = member
        return res

    text = path.read_text(encoding="utf-8", errors="replace")
    return validate_gcode_text(text, profile=profile, source_label=str(path))


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    p = argparse.ArgumentParser(prog="u1 check-gcode", description="Validate sliced .gcode or .gcode.3mf against active printer safety limits")
    p.add_argument("file", type=Path, help=".gcode, .gco, or .gcode.3mf file")
    p.add_argument("--profile", type=Path, default=None, help="explicit printer profile JSON path")
    args = p.parse_args(argv)
    profile, _, _ = load_profile(explicit_path=args.profile)
    return emit(validate_gcode_file(args.file, profile=profile))
