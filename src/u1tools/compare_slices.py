"""Read-only comparison of slicer estimates, after quality and G-code checks."""
from __future__ import annotations

import argparse
import math
import zipfile
from pathlib import Path
from typing import Any

from u1tools.gcode_check import validate_gcode_file
from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root
from u1tools.profile import PrinterProfile, load_profile


def _candidate(path: Path, approved: bool, profile: PrinterProfile) -> dict[str, Any]:
    try:
        check = validate_gcode_file(path, profile=profile)
        if check.get("gcode_member"):
            # The validator selects one plate. Never compare partial job totals.
            with zipfile.ZipFile(path) as archive:
                plates = [p for p in archive.namelist() if p.lower().endswith((".gcode", ".gco", ".g"))]
            if len(plates) != 1:
                check = {"ok": False, "error": "Compare single-plate exports only."}
    except (OSError, ValueError, RuntimeError, OverflowError, zipfile.BadZipFile) as exc:
        check = {"ok": False, "error": str(exc)}
    meta = check.get("metadata", {})
    seconds = meta.get("estimated_time_seconds")
    grams = meta.get("filament_used_g")
    if seconds is not None and seconds <= 0:
        seconds = None
    if grams is not None and (not math.isfinite(grams) or grams <= 0):
        grams = None
    excluded = []
    if not check["ok"]:
        excluded.append("check_failed")
    if not check.get("extrusion_bbox"):
        excluded.append("no_extrusion_detected")
    if seconds is None or grams is None:
        excluded.append("incomplete_estimates")
    if not approved:
        excluded.append("quality_unapproved")
    return {
        "file": str(path), "quality_approved": approved, "check_ok": check["ok"],
        "issues": check.get("issues", []), "error": check.get("error"),
        "estimated_time_seconds": seconds, "filament_used_g": grams,
        "excluded": excluded,
    }


def compare_slices(
    files: list[Path], *, approved: list[Path], profile: PrinterProfile,
) -> dict[str, Any]:
    paths = [p.resolve() for p in files]
    accepted = {p.resolve() for p in approved}
    if len(paths) < 2 or len(set(paths)) != len(paths):
        raise ValueError("Provide at least two distinct slice files, each listed once.")
    if not accepted.issubset(paths):
        raise ValueError("Every --approved file must also appear in the comparison.")

    rows = [_candidate(p, p in accepted, profile) for p in paths]
    eligible = [r for r in rows if not r["excluded"]]
    reference = rows[0]
    for row in rows:
        # A visual approval is required for a recommendation, not for seeing the estimates.
        if all(not (set(r["excluded"]) - {"quality_unapproved"}) for r in (reference, row)):
            row["delta_vs_first"] = {
                "seconds": row["estimated_time_seconds"] - reference["estimated_time_seconds"],
                "grams": round(row["filament_used_g"] - reference["filament_used_g"], 2),
            }

    def dominates(a, b):
        # A tie in one metric is fine, an overall tie is not a win.
        time = a["estimated_time_seconds"] - b["estimated_time_seconds"]
        grams = a["filament_used_g"] - b["filament_used_g"]
        return time <= 0 and grams <= 0 and (time < 0 or grams < 0)

    frontier = [r["file"] for r in eligible if not any(dominates(other, r) for other in eligible)]
    return {
        "ok": all(row["check_ok"] for row in rows),
        "tool": "u1-compare-slices", "printer": profile.name,
        "candidates": rows, "frontier": frontier,
        "recommendation": frontier[0] if len(frontier) == 1 else None,
        "hint": (
            "Compare time and material among the equally ranked or trade-off options."
            if len(frontier) > 1 else
            "Slicer estimates only. This selection does not authorize a print."
            if frontier else
            "No eligible file. Check the sliced layers, G-code, extrusion and both estimates before approving."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    parser = argparse.ArgumentParser(prog="u1 compare-slices", description=__doc__)
    parser.add_argument("files", nargs="+", type=Path, help="single-plate .gcode or .gcode.3mf exports")
    parser.add_argument("--approved", action="append", default=[], type=Path, metavar="FILE",
                        help="repeat only for candidates whose sliced quality was explicitly approved")
    parser.add_argument("--profile", type=Path, help="printer profile JSON")
    args = parser.parse_args(argv)
    try:
        if args.profile and not args.profile.is_file():
            raise ValueError(f"Missing printer profile: {args.profile}")
        profile, configured, _ = load_profile(explicit_path=args.profile)
        result = compare_slices(args.files, approved=args.approved, profile=profile)
        result["profile_configured"] = configured
        return emit(result)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        return emit({"ok": False, "tool": "u1-compare-slices", "error": str(exc)})
