"""On-demand installs with explicit target interpreters. Never change global Python."""
from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from u1tools import trellis
from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root

PACKS = ("core", "cad", "mesh-edit", "ai3d-local", "ai3d-cloud")
CLOUD = ["rembg[cpu]==2.0.93", "pillow>=10.4", "requests>=2.32,<3"]


def python_in(env: Path) -> Path:
    return env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def plan(root: Path, pack: str, multiview: bool = False) -> dict:
    if multiview and pack != "ai3d-local":
        raise ValueError("--multiview only applies to ai3d-local")
    env = root / (".venv-ai3d" if pack.startswith("ai3d-") else ".venv")
    py = python_in(env)
    steps = []
    if not py.is_file():
        steps.append(["uv", "venv", "--python", "3.12", str(env)])
    blockers = []
    if not shutil.which("uv"):
        blockers.append("Install uv using scripts/bootstrap first.")
    extra = {}
    if pack == "ai3d-local":
        from u1tools.doctor import nvidia_info

        devices = nvidia_info()["devices"]
        if not devices:
            blockers.append("No NVIDIA GPU detected. Check nvidia-smi and the driver.")
        if sys.platform not in trellis.ARCHIVES or platform.machine().lower() not in ("amd64", "x86_64"):
            blockers.append("The managed CUDA runtime targets x64 Windows and Linux.")
        override = os.getenv("U1_TRELLIS_BIN", "").strip()
        if not multiview and not override and trellis.driver_too_old(devices):
            blockers.append("The prebuilt CUDA 13 runtime requires NVIDIA driver branch 580 or newer.")
        if multiview and not override:
            for name in ("git", "cmake", "ninja", "nvcc", "cl" if os.name == "nt" else "c++"):
                if not shutil.which(name):
                    blockers.append(f"Missing build tool: {name}")
        extra = {
            "engine": "trellis2", "shape_only": True, "multiview_requested": multiview,
            "runtime": override or (trellis.MULTIVIEW if multiview else trellis.RELEASE),
            "weights_revision": trellis.WEIGHTS_REV,
            "weights_bytes": sum(item[0] for item in trellis.WEIGHTS.values()),
            "weights": list(trellis.WEIGHTS), "licenses": "docs/REQUIREMENTS.md",
        }
    else:
        deps = CLOUD if pack == "ai3d-cloud" else ["-e", "." if pack == "core" else f".[{pack}]"]
        steps.append(["uv", "pip", "install", "--python", str(py), *deps])
    return {"pack": pack, "environment": str(env), "commands": steps, "blockers": blockers, **extra}


def setup(root: Path, pack: str, multiview: bool = False, dry_run: bool = False) -> dict:
    result = plan(root, pack, multiview)
    result.update(ok=True, dry_run=dry_run, installed=False)
    if dry_run:
        return result
    if result["blockers"]:
        return dict(result, ok=False, error=" ".join(result["blockers"]))
    env = Path(result["environment"])
    for step in result["commands"]:
        subprocess.run(step, cwd=root, stdout=sys.stderr, check=True)
    if pack == "ai3d-local":
        result["cli"] = trellis.install(env, multiview)
    elif pack != "core":
        imports = {"cad": "build123d", "mesh-edit": "manifold3d, skimage.measure",
                   "ai3d-cloud": "rembg, requests, PIL.Image"}
        subprocess.run([str(python_in(env)), "-I", "-c", "import " + imports[pack]],
                       cwd=root, stdout=sys.stderr, check=True)
    return dict(result, installed=True, next="u1 doctor")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="u1 setup-pack")
    parser.add_argument("pack", choices=PACKS)
    parser.add_argument("--dry-run", action="store_true", help="plan only, no downloads or writes")
    parser.add_argument("--multiview", action="store_true", help="build pinned CUDA trellis-cli with --view")
    args = parser.parse_args(argv)
    root = repo_root()
    load_dotenv(root)
    try:
        result = setup(root, args.pack, args.multiview, args.dry_run)
    except Exception as exc:
        # Do not echo signed redirect URLs on HTTP errors.
        message = str(exc) if isinstance(exc, (ValueError, subprocess.CalledProcessError)) else type(exc).__name__
        result = {"ok": False, "error": message, "pack": args.pack, "hint": "Check stderr, disk, network and u1 doctor."}
    return emit({"tool": "u1-setup-pack", **result})
