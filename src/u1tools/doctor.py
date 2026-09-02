from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from u1tools import __version__
from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root, which_openscad, which_orca

REQUIRED_SKILLS = (
    "u1-pipeline",
    "compiling-cad",
    "inspecting-geometry",
    "validating-dfam",
    "assembling-3mf",
    "slicing-orca",
    "controlling-u1",
    "checking-environment",
)

CORE_IMPORTS = ("numpy", "trimesh", "PIL", "lxml", "requests", "scipy")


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


def collect() -> dict:
    root = repo_root()
    load_dotenv(root)
    py = sys.version_info
    imports = _import_status()
    openscad = which_openscad()
    orca = which_orca()
    skills = _skill_status(root)
    agent_md = (root / "agent.md").is_file() or (root / "AGENT.md").is_file()
    qsg = (root / "Manual_Asset" / "Snapmaker_U1_Quick_Start_Guide_V1.2.0.md").is_file()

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
        errors.append("Missing Python packages: " + ", ".join(missing_imports) + ". Run scripts/bootstrap.sh")

    if not agent_md:
        errors.append("agent.md is missing — it is the U1 source of truth for LLMs")
    if not qsg:
        warnings.append("Quick Start markdown is missing under Manual_Asset/")
    missing_skills = [k for k, ok in skills.items() if not ok]
    if missing_skills:
        errors.append("Missing project skills: " + ", ".join(missing_skills))

    scad_info = None
    if openscad is None:
        errors.append(
            "OpenSCAD CLI not found. Install it (macOS: brew install --cask openscad) "
            "or set OPENSCAD_PATH. Compile/preview loops cannot run without it."
        )
    else:
        code, out, err = _run([str(openscad), "--version"])
        scad_info = {"path": str(openscad), "version": out or err, "ok": code == 0}
        if code != 0:
            warnings.append(f"OpenSCAD --version failed: {err or out}")

    orca_info = None
    if orca is None:
        warnings.append(
            "Snapmaker Orca / OrcaSlicer CLI not found. Slicing is optional (Metodo B). "
            "Set ORCA_SLICER_BIN or install Snapmaker Orca. Default hand-off is still: open the 3MF in Snapmaker Orca."
        )
    else:
        orca_info = {"path": str(orca), "ok": True}

    host = os.environ.get("SNAPMAKER_U1_HOST", "").strip()
    printer = {"configured": bool(host), "host": host or None, "port": int(os.environ.get("SNAPMAKER_U1_PORT", "7125"))}
    if not host:
        warnings.append("SNAPMAKER_U1_HOST unset — printer status/upload disabled until configured.")

    core_ok = not errors
    payload = {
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
        "printer": printer,
        "knowledge": {"agent_md": agent_md, "quick_start_md": qsg, "skills": skills},
        "path_uv": bool(shutil.which("uv")),
        "errors": errors,
        "warnings": warnings,
        "tiers": {
            "core_llm_cad_loop": core_ok,
            "slicing": orca is not None,
            "printer": bool(host),
        },
        "next": (
            "Core loop ready: compile → preview → dfam → assemble-3mf."
            if core_ok
            else "Fix errors, then re-run: python scripts/u1 doctor"
        ),
    }
    return payload


def main(argv: list[str] | None = None) -> int:
    return emit(collect())
