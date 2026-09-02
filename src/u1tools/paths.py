from __future__ import annotations

import os
import shutil
from pathlib import Path

REPO_MARKERS = ("pyproject.toml", "AGENT.md", "agent.md")


def repo_root(start: Path | None = None) -> Path:
    here = (start or Path.cwd()).resolve()
    for candidate in (here, *here.parents):
        if any((candidate / m).exists() for m in REPO_MARKERS):
            return candidate
    return here


def load_dotenv(root: Path | None = None) -> None:
    env_file = (root or repo_root()) / ".env"
    if not env_file.is_file():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        os.environ.setdefault(key, value)


def user_apps_dir() -> Path:
    """Per-user install location used by scripts/bootstrap.py (no admin needed)."""
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "AgentStampanteU1" / "apps"
    return Path.home() / "Applications"


def which_openscad() -> Path | None:
    env = os.environ.get("OPENSCAD_PATH")
    if env:
        p = Path(env).expanduser()
        if p.is_file():
            return p
    found = shutil.which("openscad") or shutil.which("OpenSCAD") or shutil.which("openscad.exe")
    if found:
        return Path(found)
    home = Path.home()
    apps = user_apps_dir()
    candidates = [
        Path("/Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD"),
        Path("/Applications/OpenSCAD-nightly.app/Contents/MacOS/OpenSCAD"),
        home / "Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD",
        home / "Applications/OpenSCAD-nightly.app/Contents/MacOS/OpenSCAD",
        apps / "OpenSCAD.app" / "Contents" / "MacOS" / "OpenSCAD",
        apps / "OpenSCAD" / "openscad.exe",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "OpenSCAD" / "openscad.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "OpenSCAD" / "openscad.exe",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    if os.name == "nt" and apps.is_dir():
        hits = list(apps.glob("**/openscad.exe"))
        if hits:
            return hits[0]
    return None


def which_orca() -> Path | None:
    env = os.environ.get("ORCA_SLICER_BIN")
    if env:
        p = Path(env).expanduser()
        if p.is_file():
            return p
    for name in (
        "orca-slicer",
        "orcaslicer",
        "OrcaSlicer",
        "Snapmaker_Orca",
        "Snapmaker_Orca.exe",
        "orca-slicer.exe",
    ):
        found = shutil.which(name)
        if found:
            return Path(found)
    home = Path.home()
    apps = user_apps_dir()
    candidates = [
        Path("/Applications/Snapmaker Orca.app/Contents/MacOS/Snapmaker_Orca"),
        Path("/Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer"),
        home / "Applications/Snapmaker Orca.app/Contents/MacOS/Snapmaker_Orca",
        home / "Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer",
        apps / "Snapmaker Orca.app" / "Contents" / "MacOS" / "Snapmaker_Orca",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Snapmaker Orca" / "Snapmaker_Orca.exe",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "OrcaSlicer" / "orca-slicer.exe",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    if os.name == "nt" and apps.is_dir():
        for name in ("Snapmaker_Orca.exe", "orca-slicer.exe", "OrcaSlicer.exe"):
            hits = list(apps.glob(f"**/{name}"))
            if hits:
                return hits[0]
    return None
