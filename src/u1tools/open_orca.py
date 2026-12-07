from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from u1tools.iojson import emit
from u1tools.paths import SLICER_DISPLAY_NAMES, load_dotenv, repo_root, which_slicer
from u1tools.profile import load_profile


def _macos_app_bundle(binary: Path) -> Path | None:
    for parent in binary.parents:
        if parent.suffix == ".app":
            return parent
    return None


def open_in_slicer(path: Path, *, slicer_type: str | None = None) -> dict:
    root = repo_root()
    profile, _, _ = load_profile(root)
    path = path.resolve()
    if not path.is_file():
        return {"ok": False, "tool": "u1-open", "error": f"missing file: {path}"}

    wanted = slicer_type or profile.slicer.get("type")
    if wanted == "none":
        wanted = None
    found_type, binary = which_slicer(
        preferred_type=wanted,
        configured_bin=None if slicer_type else profile.slicer.get("bin"),
    )
    if binary is None:
        display = SLICER_DISPLAY_NAMES.get(wanted or "", "il tuo slicer")
        return {
            "ok": False,
            "tool": "u1-open",
            "error": f"Slicer not found ({display})",
            "hint": (
                f"Install {display} (e.g. Snapmaker Orca, OrcaSlicer, PrusaSlicer or Bambu Studio), "
                "then double-click the .3mf or drag it onto the slicer window. File → Import also works."
            ),
            "file": str(path),
        }

    display = SLICER_DISPLAY_NAMES.get(found_type or "", binary.name)
    try:
        if sys.platform == "darwin":
            app = _macos_app_bundle(binary)
            if app is not None:
                subprocess.Popen(["open", "-a", str(app), str(path)])
            else:
                subprocess.Popen(["open", str(path)])
        elif os.name == "nt":
            subprocess.Popen([str(binary), str(path)])
        else:
            subprocess.Popen([str(binary), str(path)])
    except OSError as exc:
        return {"ok": False, "tool": "u1-open", "error": str(exc), "file": str(path)}
    return {
        "ok": True,
        "tool": "u1-open",
        "file": str(path),
        "slicer": found_type,
        "slicer_name": display,
        "orca": str(binary),
        "binary": str(binary),
        "hint": f"{display} should open. If the model is empty, use File → Import on the same file.",
    }


# Backward-compatible alias
open_in_orca = open_in_slicer


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    p = argparse.ArgumentParser(prog="u1 open")
    p.add_argument("file", type=Path, help=".3mf or .stl to open in your configured slicer")
    p.add_argument("--slicer", default=None, help="override slicer type (e.g. snapmaker-orca, orcaslicer, prusaslicer, bambu-studio, cura)")
    args = p.parse_args(argv)
    return emit(open_in_slicer(args.file, slicer_type=args.slicer))
