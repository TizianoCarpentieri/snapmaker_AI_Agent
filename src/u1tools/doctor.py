from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from u1tools import __version__
from u1tools.iojson import emit
from u1tools.paths import detect_slicers, load_dotenv, repo_root, which_openscad, which_orca, which_slicer
from u1tools.profile import load_profile

REQUIRED_SKILLS = (
    "u1-pipeline",
    "compiling-cad",
    "inspecting-geometry",
    "validating-dfam",
    "assembling-3mf",
    "slicing-orca",
    "controlling-u1",
    "checking-environment",
    "configuring-printer",
)

CORE_IMPORTS = ("numpy", "trimesh", "PIL", "lxml", "requests", "scipy", "rtree")


def _run(cmd: list[str], timeout: float = 8) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout.strip(), p.stderr.strip()
    except FileNotFoundError:
        return 127, "", "not found"
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"


def _import_status() -> dict[str, bool]:
    out: dict[str, bool] = {}
    for name in CORE_IMPORTS:
        try:
            __import__(name if name != "PIL" else "PIL.Image")
            out[name] = True
        except Exception:
            out[name] = False
    return out


def _skill_status(root: Path) -> dict[str, bool]:
    base = root / "skills"
    return {name: (base / name / "SKILL.md").is_file() for name in REQUIRED_SKILLS}


def _bootstrap_cmd_hint() -> str:
    if os.name == "nt":
        return r"powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1"
    return "bash scripts/bootstrap.sh"


def _openscad_install_hint() -> str:
    if os.name == "nt":
        return r"Run `powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1` or install OpenSCAD and set OPENSCAD_PATH"
    if sys.platform == "darwin":
        return "Run `bash scripts/bootstrap.sh` (or `brew install --cask openscad`) or set OPENSCAD_PATH"
    return "Install OpenSCAD via your package manager (e.g. `sudo apt install openscad`) or set OPENSCAD_PATH"


def _is_flattened_json(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return isinstance(data, dict) and "inherits" not in data
    except Exception:
        return False


def _flattened_profiles_status(root: Path, profile) -> dict[str, Any]:
    machine = profile.slicer.get("machine_profile") or os.environ.get("U1_ORCA_MACHINE", "").strip()
    process = profile.slicer.get("process_profile") or os.environ.get("U1_ORCA_PROCESS", "").strip()
    filaments = list(profile.slicer.get("filament_profiles") or [])
    env_fil = os.environ.get("U1_ORCA_FILAMENT", "").strip()
    if not filaments and env_fil:
        filaments = [env_fil]

    machine_ok = bool(machine) and _is_flattened_json(Path(machine))
    process_ok = bool(process) and _is_flattened_json(Path(process))
    filaments_ok = bool(filaments) and all(_is_flattened_json(Path(f)) for f in filaments)

    local_dir = root / "profiles" / "local"
    local_files = sorted(str(p) for p in local_dir.rglob("*.json")) if local_dir.is_dir() else []

    ready = machine_ok and process_ok and filaments_ok
    return {
        "ready": ready,
        "machine": machine or None,
        "machine_ok": machine_ok,
        "process": process or None,
        "process_ok": process_ok,
        "filaments": filaments,
        "filaments_ok": filaments_ok,
        "local_files_count": len(local_files),
    }


def collect(root: Path | None = None) -> dict[str, Any]:
    root = root or repo_root()
    load_dotenv(root)
    profile, profile_configured, profile_file = load_profile(root)

    py = sys.version_info
    imports = _import_status()
    openscad = which_openscad()
    slicers = detect_slicers()
    active_slicer_type, active_slicer_bin = which_slicer(
        preferred_type=profile.slicer.get("type"),
        configured_bin=profile.slicer.get("bin"),
    )
    cli_slicer_type, cli_slicer_bin = which_slicer(
        preferred_type=profile.slicer.get("type"),
        configured_bin=profile.slicer.get("bin"),
        cli_only=True,
    )
    orca = which_orca()
    skills = _skill_status(root)
    agent_md = (root / "agent.md").is_file() or (root / "AGENT.md").is_file()
    qsg = (root / "Manual_Asset" / "Snapmaker_U1_Quick_Start_Guide_V1.2.0.md").is_file()
    printer_doc_ok = bool(profile.docs) and (root / profile.docs).is_file()

    errors: list[str] = []
    warnings: list[str] = []

    if py < (3, 11):
        errors.append(f"Python {py.major}.{py.minor} is too old; need >= 3.11")
    if py >= (3, 14):
        warnings.append(
            f"Python {py.major}.{py.minor} is newer than the CAD extra (build123d/OCCT need 3.11–3.12). "
            "Use `uv python install 3.12` and recreate .venv for full CAD."
        )
    if py >= (3, 13):
        warnings.append("build123d extra is skipped on Python >= 3.13; OpenSCAD is the guaranteed CAD path.")

    missing_imports = [k for k, ok in imports.items() if not ok]
    if missing_imports:
        errors.append(f"Missing Python packages: {', '.join(missing_imports)}. Run `{_bootstrap_cmd_hint()}`")

    if not agent_md:
        errors.append("agent.md is missing — it is the universal source of truth for LLMs")
    if not qsg:
        warnings.append("Quick Start markdown is missing under Manual_Asset/")
    missing_skills = [k for k, ok in skills.items() if not ok]
    if missing_skills:
        errors.append("Missing project skills: " + ", ".join(missing_skills))

    scad_info = None
    if openscad is None:
        errors.append(
            f"OpenSCAD CLI not found. {_openscad_install_hint()}. Compile/preview loops cannot run without it."
        )
    else:
        code, out, err = _run([str(openscad), "--version"])
        scad_info = {"path": str(openscad), "version": out or err, "ok": code == 0}
        if code != 0:
            warnings.append(f"OpenSCAD --version failed: {err or out}")

    if not profile_configured:
        warnings.append(
            "Printer profile not configured yet (.u1/profile.json missing; defaulting to Snapmaker U1). "
            "Run `python scripts/u1 discover` and `python scripts/u1 init` to customize for your printer."
        )

    flattened = _flattened_profiles_status(root, profile)
    orca_info = {"path": str(orca), "ok": True} if orca else None
    slicer_info = (
        {
            "type": active_slicer_type,
            "path": str(active_slicer_bin),
            "cli_slice_capable": cli_slicer_bin is not None,
            "flattened_profiles": flattened,
            "ok": True,
        }
        if active_slicer_bin
        else None
    )

    if active_slicer_bin is None:
        warnings.append(
            "No 3D slicer binary detected on this PC. You can still generate .3mf/.stl files and transfer them, "
            "or install a slicer (e.g. Snapmaker Orca / OrcaSlicer / PrusaSlicer / Bambu Studio)."
        )
    elif cli_slicer_bin is not None and not flattened["ready"]:
        warnings.append(
            "CLI slicer found, but flattened profiles are not configured yet. "
            "Headless slicing (Level 1/2) needs flattened JSONs: run `python scripts/u1 profiles sync`."
        )

    backend_type = str(profile.backend.get("type") or "none")
    host = profile.effective_host()
    port = profile.effective_port()
    printer = {
        "backend": backend_type,
        "configured": backend_type != "none" and bool(host),
        "host": host or None,
        "port": port,
        "autonomy_level": profile.autonomy_level,
    }
    if backend_type != "none" and not host and profile.autonomy_level >= 1:
        warnings.append(
            f"Backend '{backend_type}' selected with autonomy level {profile.autonomy_level}, "
            "but no printer host is configured (set PRINTER_HOST or run `u1 profile set --host <IP>`)."
        )

    core_ok = not errors
    slicing_ready = bool(cli_slicer_bin is not None and flattened["ready"])
    printer_ready = backend_type != "none" and bool(host)

    return {
        "ok": core_ok,
        "tool": "u1-doctor",
        "version": __version__,
        "repo": str(root),
        "platform": {"system": platform.system(), "machine": platform.machine()},
        "python": {
            "executable": sys.executable,
            "version": platform.python_version(),
            "ok_for_core": py >= (3, 11),
            "ok_for_build123d": (3, 11) <= py < (3, 13),
        },
        "imports": imports,
        "openscad": scad_info,
        "orca": orca_info,
        "slicer": slicer_info,
        "slicers_detected": list(slicers.keys()),
        "profile": {
            "configured": profile_configured,
            "path": str(profile_file),
            "id": profile.id,
            "name": profile.name,
            "bed_mm": profile.bed_mm,
            "extruders": profile.extruders,
            "nozzle_mm": profile.nozzle_mm,
            "autonomy_level": profile.autonomy_level,
            "docs_present": printer_doc_ok,
        },
        "printer": printer,
        "knowledge": {"agent_md": agent_md, "quick_start_md": qsg, "skills": skills},
        "path_uv": bool(shutil.which("uv")),
        "errors": errors,
        "warnings": warnings,
        "tiers": {
            "core_llm_cad_loop": core_ok,
            "slicing": slicing_ready,
            "slicer_gui": active_slicer_bin is not None,
            "printer": printer_ready,
        },
        "next": (
            "Core loop ready: compile → preview → dfam → assemble/handoff."
            if core_ok
            else f"Fix errors (or run `{_bootstrap_cmd_hint()}`), then re-run: python scripts/u1 doctor"
        ),
    }


def main(argv: list[str] | None = None) -> int:
    return emit(collect())
