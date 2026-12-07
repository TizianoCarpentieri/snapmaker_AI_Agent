from __future__ import annotations

import argparse
import os
import platform
import shutil
import sys
from pathlib import Path
from typing import Any

from u1tools.iojson import emit
from u1tools.paths import (
    detect_slicers,
    load_dotenv,
    repo_root,
    upsert_env,
    which_openscad,
)
from u1tools.profile import (
    VALID_BACKENDS,
    VALID_SLICERS,
    PrinterProfile,
    default_tool_labels,
    list_presets,
    load_preset,
    load_profile,
    parse_vec3,
    save_profile,
)


def _find_local_flattened_profiles(root: Path) -> list[str]:
    local_dir = root / "profiles" / "local"
    if not local_dir.is_dir():
        return []
    return sorted(str(p) for p in local_dir.rglob("*.json"))


def discover(root: Path | None = None) -> dict[str, Any]:
    """Inspect the host environment (read-only) to power Quick Mode and Guided Discovery."""
    base = root or repo_root()
    load_dotenv(base)
    profile, configured, ppath = load_profile(base)
    openscad = which_openscad()
    slicers = detect_slicers()
    presets = list_presets(base)
    flattened = _find_local_flattened_profiles(base)

    recommended_slicer = next(
        (k for k in ("snapmaker-orca", "orcaslicer", "bambu-studio", "prusaslicer", "cura") if k in slicers),
        None,
    )
    quick_options = [
        {
            "mode": "quick-snapmaker-u1",
            "label": "Snapmaker U1 (4 testine, 270³ mm, Snapmaker Orca)",
            "command": "python scripts/u1 init --preset snapmaker-u1",
        },
        {
            "mode": "quick-klipper",
            "label": "Stampante Klipper / Moonraker generica (Voron, K1, Ender-3 V3, Neptune 4, QIDI, Sovol)",
            "command": "python scripts/u1 init --preset klipper-generic",
        },
        {
            "mode": "quick-fdm",
            "label": "Qualsiasi stampante FDM in modalità Slicer-First (.3mf pronto per Orca / Prusa / Bambu)",
            "command": "python scripts/u1 init --preset fdm-generic",
        },
    ]

    return {
        "ok": True,
        "tool": "u1-discover",
        "platform": {"system": platform.system(), "release": platform.release(), "machine": platform.machine()},
        "python": {"executable": sys.executable, "version": platform.python_version()},
        "uv": shutil.which("uv"),
        "openscad": str(openscad) if openscad else None,
        "slicers": slicers,
        "recommended_slicer": recommended_slicer,
        "profile": {
            "configured": configured,
            "path": str(ppath),
            "active_id": profile.id,
            "active_name": profile.name,
            "backend": profile.backend.get("type"),
            "autonomy_level": profile.autonomy_level,
        },
        "presets": presets,
        "flattened_profiles": flattened,
        "quick_options": quick_options,
        "hint": (
            "Profile already configured. Proceed with CAD or run `u1 profile set` to adjust settings."
            if configured
            else "No `.u1/profile.json` yet. Offer the user Quick Mode (pick a preset) or Guided Mode (3-4 short questions), then run `u1 init`."
        ),
    }


def init_profile(
    *,
    root: Path | None = None,
    preset: str = "snapmaker-u1",
    name: str | None = None,
    bed: str | None = None,
    safe_bed: str | None = None,
    extruders: int | None = None,
    nozzle: float | None = None,
    max_nozzle_temp: int | None = None,
    max_bed_temp: int | None = None,
    slicer: str | None = None,
    slicer_bin: str | None = None,
    backend: str | None = None,
    host: str | None = None,
    port: int | None = None,
    camera_url: str | None = None,
    autonomy: int | None = None,
    auto_flatten: bool = False,
    write_dotenv: bool = True,
) -> dict[str, Any]:
    base = root or repo_root()
    load_dotenv(base)
    try:
        prof = load_preset(preset, base)
    except Exception as exc:
        return {"ok": False, "tool": "u1-init", "error": str(exc)}

    detected_slicers = detect_slicers()
    try:
        if name:
            prof.name = name.strip()
        if bed:
            prof.bed_mm = parse_vec3(bed)
            if not safe_bed:
                prof.safe_bed_mm = [max(10.0, b - 15.0) for b in prof.bed_mm]
        if safe_bed:
            prof.safe_bed_mm = parse_vec3(safe_bed)
        if extruders is not None:
            prof.extruders = max(1, int(extruders))
            prof.tool_labels = default_tool_labels(prof.extruders, vendor=prof.vendor)
        if nozzle is not None:
            prof.nozzle_mm = float(nozzle)
            prof.min_wall_mm = round(prof.nozzle_mm * 2.0, 3)
        if max_nozzle_temp is not None:
            prof.max_nozzle_temp = int(max_nozzle_temp)
        if max_bed_temp is not None:
            prof.max_bed_temp = int(max_bed_temp)

        if slicer:
            prof.slicer["type"] = slicer
        elif prof.slicer.get("type") not in detected_slicers and detected_slicers:
            # Prefer preset's slicer if installed; otherwise keep preset type unless generic.
            if prof.id in {"fdm-generic", "klipper-generic"}:
                best = next(iter(detected_slicers))
                prof.slicer["type"] = best

        if slicer_bin:
            prof.slicer["bin"] = str(Path(slicer_bin).expanduser())
        elif prof.slicer.get("type") in detected_slicers:
            prof.slicer["bin"] = detected_slicers[prof.slicer["type"]]["path"]

        if backend:
            prof.backend["type"] = backend
        if host is not None:
            prof.backend["host"] = host.strip()
        if port is not None:
            prof.backend["port"] = int(port)
        if camera_url is not None:
            prof.backend["camera_snapshot_url"] = camera_url.strip()

        if autonomy is not None:
            prof.autonomy_level = int(autonomy)
        elif prof.backend["type"] == "none":
            prof.autonomy_level = 0

        if prof.autonomy_level >= 1 and prof.backend["type"] == "none":
            return {
                "ok": False,
                "tool": "u1-init",
                "error": "autonomy_level >= 1 requires a network backend (moonraker-u1 or moonraker-generic), not 'none'.",
            }

        prof = PrinterProfile.from_dict(prof.to_dict())
    except Exception as exc:
        return {"ok": False, "tool": "u1-init", "error": str(exc)}

    flatten_report: dict[str, Any] | None = None
    if auto_flatten:
        try:
            from u1tools.profiles_flatten import sync_profiles

            flatten_report = sync_profiles(root=base, profile=prof)
            if flatten_report.get("ok"):
                if flatten_report.get("machine"):
                    prof.slicer["machine_profile"] = flatten_report["machine"]
                if flatten_report.get("process"):
                    prof.slicer["process_profile"] = flatten_report["process"]
                if flatten_report.get("filaments"):
                    prof.slicer["filament_profiles"] = flatten_report["filaments"]
        except Exception as exc:
            flatten_report = {"ok": False, "error": str(exc)}

    saved_path = save_profile(prof, base)

    env_updates: dict[str, str] = {}
    if write_dotenv:
        if prof.slicer.get("bin"):
            env_updates["SLICER_BIN"] = prof.slicer["bin"]
            if prof.slicer.get("type") in {"snapmaker-orca", "orcaslicer"}:
                env_updates["ORCA_SLICER_BIN"] = prof.slicer["bin"]
        if prof.backend.get("host"):
            env_updates["PRINTER_HOST"] = prof.backend["host"]
            env_updates["PRINTER_PORT"] = str(prof.backend["port"])
            if prof.backend.get("type") == "moonraker-u1":
                env_updates["SNAPMAKER_U1_HOST"] = prof.backend["host"]
                env_updates["SNAPMAKER_U1_PORT"] = str(prof.backend["port"])
        if prof.backend.get("camera_snapshot_url"):
            env_updates["PRINTER_CAMERA_URL"] = prof.backend["camera_snapshot_url"]
        if prof.slicer.get("machine_profile"):
            env_updates["U1_ORCA_MACHINE"] = prof.slicer["machine_profile"]
        if prof.slicer.get("process_profile"):
            env_updates["U1_ORCA_PROCESS"] = prof.slicer["process_profile"]
        if prof.slicer.get("filament_profiles"):
            env_updates["U1_ORCA_FILAMENT"] = prof.slicer["filament_profiles"][0]
        if env_updates:
            upsert_env(base, env_updates)

    return {
        "ok": True,
        "tool": "u1-init",
        "path": str(saved_path),
        "profile": prof.to_dict(),
        "env_updated": sorted(env_updates.keys()),
        "flatten": flatten_report,
        "hint": (
            f"Profile '{prof.name}' saved (autonomy level {prof.autonomy_level}, "
            f"backend {prof.backend['type']}, slicer {prof.slicer['type']}). "
            "Run `python scripts/u1 doctor` to verify readiness."
        ),
    }


def main_discover(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(prog="u1 discover").parse_args(argv)
    return emit(discover())


def main_init(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="u1 init", description="Configure active printer profile (.u1/profile.json)")
    p.add_argument("--preset", default="snapmaker-u1", help="Preset id from printers/ (e.g. snapmaker-u1, klipper-generic, fdm-generic)")
    p.add_argument("--name", default=None, help="Custom display name")
    p.add_argument("--bed", default=None, help="Nominal build volume X,Y,Z in mm (e.g. 220,220,250)")
    p.add_argument("--safe-bed", default=None, help="Safe build volume X,Y,Z in mm")
    p.add_argument("--extruders", type=int, default=None, help="Number of extruders / toolheads")
    p.add_argument("--nozzle", type=float, default=None, help="Nozzle diameter in mm (e.g. 0.4)")
    p.add_argument("--max-nozzle-temp", type=int, default=None)
    p.add_argument("--max-bed-temp", type=int, default=None)
    p.add_argument("--slicer", choices=VALID_SLICERS, default=None)
    p.add_argument("--slicer-bin", default=None)
    p.add_argument("--backend", choices=VALID_BACKENDS, default=None)
    p.add_argument("--host", default=None, help="Printer IP or hostname for Moonraker")
    p.add_argument("--port", type=int, default=None, help="Moonraker port (default 7125)")
    p.add_argument("--camera-url", default=None, help="Fresh camera snapshot URL")
    p.add_argument("--autonomy", type=int, choices=(0, 1, 2), default=None, help="0=3MF handoff, 1=slice+upload, 2=guided start")
    p.add_argument("--auto-flatten", action="store_true", help="Automatically flatten local slicer profiles into profiles/local/")
    p.add_argument("--no-dotenv", action="store_true", help="Do not update .env")
    args = p.parse_args(argv)
    return emit(
        init_profile(
            preset=args.preset,
            name=args.name,
            bed=args.bed,
            safe_bed=args.safe_bed,
            extruders=args.extruders,
            nozzle=args.nozzle,
            max_nozzle_temp=args.max_nozzle_temp,
            max_bed_temp=args.max_bed_temp,
            slicer=args.slicer,
            slicer_bin=args.slicer_bin,
            backend=args.backend,
            host=args.host,
            port=args.port,
            camera_url=args.camera_url,
            autonomy=args.autonomy,
            auto_flatten=args.auto_flatten,
            write_dotenv=not args.no_dotenv,
        )
    )
