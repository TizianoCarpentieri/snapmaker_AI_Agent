from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root, which_orca


def open_in_orca(path: Path) -> dict:
    path = path.resolve()
    if not path.is_file():
        return {"ok": False, "tool": "u1-open", "error": f"missing file: {path}"}
    binary = which_orca()
    if binary is None:
        return {
            "ok": False,
            "tool": "u1-open",
            "error": "Snapmaker Orca not found",
            "hint": (
                "Install Snapmaker Orca, then double-click the .3mf "
                "or drag it onto the Orca window. File → Import also works."
            ),
            "file": str(path),
        }
    try:
        if sys.platform == "darwin":
            app = binary.parents[2] if binary.name == "Snapmaker_Orca" else None
            if app and app.suffix == ".app":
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
        "orca": str(binary),
        "hint": "Orca should open. If the model is empty, use File → Import on the same file.",
    }


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    p = argparse.ArgumentParser(prog="u1 open")
    p.add_argument("file", type=Path, help=".3mf or .stl to open in Snapmaker Orca")
    args = p.parse_args(argv)
    return emit(open_in_orca(args.file))
