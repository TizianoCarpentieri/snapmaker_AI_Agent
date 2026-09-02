#!/usr/bin/env python3
"""Cross-platform bootstrap: Python 3.12 venv, OpenSCAD, Snapmaker Orca.

Stdlib only so it runs on a fresh clone (Windows or macOS) before the venv exists.
"""
from __future__ import annotations

import argparse
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OPENSCAD_MAC = "https://files.openscad.org/snapshots/OpenSCAD-2026.09.01.dmg"
OPENSCAD_WIN = "https://files.openscad.org/snapshots/OpenSCAD-2026.09.01-x86-64.zip"
ORCA_MAC = "https://github.com/Snapmaker/OrcaSlicer/releases/download/V2.3.6/Snapmaker_Orca_Mac_universal_V2.3.6.dmg"
ORCA_WIN = "https://github.com/Snapmaker/OrcaSlicer/releases/download/V2.3.6/Snapmaker_Orca_Windows_V2.3.6_portable.zip"

VSCODE_EXTS = (
    "ms-python.python",
    "ms-toolsai.jupyter",
    "bernhard-42.ocp-cad-viewer",
    "slevesque.vscode-3dviewer",
    "Antyos.openscad",
    "thijsdaniels.vscode-openscad-preview",
)


def log(msg: str) -> None:
    print(f"==> {msg}", flush=True)


def warn(msg: str) -> None:
    print(f"WARN: {msg}", file=sys.stderr, flush=True)


def apps_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "AgentStampanteU1" / "apps"
    return Path.home() / "Applications"


def which_uv() -> str | None:
    found = shutil.which("uv")
    if found:
        return found
    home = Path.home()
    for cand in (
        home / ".local" / "bin" / "uv",
        home / ".cargo" / "bin" / "uv",
        Path(os.environ.get("USERPROFILE", str(home))) / ".local" / "bin" / "uv.exe",
    ):
        if cand.is_file():
            return str(cand)
    return None


def install_uv() -> str:
    existing = which_uv()
    if existing:
        return existing
    log("Installing uv (https://docs.astral.sh/uv/)")
    if os.name == "nt":
        cmd = 'powershell -ExecutionPolicy Bypass -c "irm https://astral.sh/uv/install.ps1 | iex"'
        subprocess.check_call(cmd, shell=True)
    else:
        subprocess.check_call("curl -LsSf https://astral.sh/uv/install.sh | sh", shell=True)
    found = which_uv()
    if not found:
        raise SystemExit("uv installed but not on PATH. Close the terminal, reopen, re-run bootstrap.")
    return found


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    log(f"Downloading {url}")
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": "AgentStampanteU1-bootstrap"})
    with urllib.request.urlopen(req, context=ctx, timeout=600) as resp, dest.open("wb") as out:
        shutil.copyfileobj(resp, out)


def _run(cmd: list[str], **kw) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=True, text=True, **kw)


def install_openscad_mac(dest_app: Path) -> Path:
    dmg = Path(tempfile.gettempdir()) / "OpenSCAD-bootstrap.dmg"
    download(OPENSCAD_MAC, dmg)
    listing = subprocess.check_output(["hdiutil", "attach", "-nobrowse", "-readonly", str(dmg)], text=True)
    mnt = listing.strip().splitlines()[-1].split("\t")[-1].strip()
    try:
        src = Path(mnt) / "OpenSCAD.app"
        if dest_app.exists():
            shutil.rmtree(dest_app)
        shutil.copytree(src, dest_app)
    finally:
        subprocess.run(["hdiutil", "detach", mnt], check=False, capture_output=True)
    bin_path = dest_app / "Contents" / "MacOS" / "OpenSCAD"
    subprocess.run(["xattr", "-cr", str(dest_app)], check=False)
    return bin_path


def install_openscad_win(dest_dir: Path) -> Path:
    zpath = Path(tempfile.gettempdir()) / "OpenSCAD-bootstrap.zip"
    download(OPENSCAD_WIN, zpath)
    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zpath) as z:
        z.extractall(dest_dir)
    hits = list(dest_dir.glob("**/openscad.exe"))
    if not hits:
        raise SystemExit("OpenSCAD zip extracted but openscad.exe not found")
    return hits[0]


def install_orca_mac(dest_app: Path) -> Path:
    dmg = Path(tempfile.gettempdir()) / "SnapmakerOrca-bootstrap.dmg"
    download(ORCA_MAC, dmg)
    listing = subprocess.check_output(["hdiutil", "attach", "-nobrowse", "-readonly", str(dmg)], text=True)
    mnt = listing.strip().splitlines()[-1].split("\t")[-1].strip()
    try:
        src = Path(mnt) / "Snapmaker Orca.app"
        if dest_app.exists():
            shutil.rmtree(dest_app)
        shutil.copytree(src, dest_app)
    finally:
        subprocess.run(["hdiutil", "detach", mnt], check=False, capture_output=True)
    subprocess.run(["xattr", "-cr", str(dest_app)], check=False)
    return dest_app / "Contents" / "MacOS" / "Snapmaker_Orca"


def install_orca_win(dest_dir: Path) -> Path:
    zpath = Path(tempfile.gettempdir()) / "SnapmakerOrca-bootstrap.zip"
    download(ORCA_WIN, zpath)
    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zpath) as z:
        z.extractall(dest_dir)
    for name in ("Snapmaker_Orca.exe", "orca-slicer.exe", "OrcaSlicer.exe"):
        hits = list(dest_dir.glob(f"**/{name}"))
        if hits:
            return hits[0]
    raise SystemExit("Orca zip extracted but executable not found")


def find_openscad() -> Path | None:
    env = os.environ.get("OPENSCAD_PATH")
    if env and Path(env).is_file():
        return Path(env)
    w = shutil.which("openscad") or shutil.which("openscad.exe")
    if w:
        return Path(w)
    apps = apps_dir()
    for p in (
        Path("/Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD"),
        Path.home() / "Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD",
        apps / "OpenSCAD.app" / "Contents" / "MacOS" / "OpenSCAD",
        apps / "OpenSCAD" / "openscad.exe",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "OpenSCAD" / "openscad.exe",
    ):
        if p.is_file():
            return p
    return None


def find_orca() -> Path | None:
    env = os.environ.get("ORCA_SLICER_BIN")
    if env and Path(env).is_file():
        return Path(env)
    w = shutil.which("Snapmaker_Orca") or shutil.which("orca-slicer") or shutil.which("Snapmaker_Orca.exe")
    if w:
        return Path(w)
    apps = apps_dir()
    for p in (
        Path("/Applications/Snapmaker Orca.app/Contents/MacOS/Snapmaker_Orca"),
        Path.home() / "Applications/Snapmaker Orca.app/Contents/MacOS/Snapmaker_Orca",
        apps / "Snapmaker Orca.app" / "Contents" / "MacOS" / "Snapmaker_Orca",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Snapmaker Orca" / "Snapmaker_Orca.exe",
    ):
        if p.is_file():
            return p
    if os.name == "nt" and apps.is_dir():
        hits = list(apps.glob("**/Snapmaker_Orca.exe")) + list(apps.glob("**/orca-slicer.exe"))
        if hits:
            return hits[0]
    return None


def write_env(openscad: Path | None, orca: Path | None) -> None:
    env_path = ROOT / ".env"
    if not env_path.exists() and (ROOT / ".env.example").exists():
        env_path.write_text((ROOT / ".env.example").read_text(encoding="utf-8"), encoding="utf-8")
        log("Wrote .env from .env.example")
    if not env_path.exists():
        env_path.write_text("", encoding="utf-8")
    text = env_path.read_text(encoding="utf-8")
    def upsert(key: str, value: str) -> None:
        nonlocal text
        line = f"{key}={value}"
        if f"{key}=" in text:
            lines = []
            for raw in text.splitlines():
                if raw.startswith(f"{key}=") and not raw.strip().startswith("#"):
                    lines.append(line)
                else:
                    lines.append(raw)
            text = "\n".join(lines) + ("\n" if text.endswith("\n") else "")
        else:
            text = text.rstrip() + f"\n{line}\n"
    if openscad:
        upsert("OPENSCAD_PATH", str(openscad))
    if orca:
        upsert("ORCA_SLICER_BIN", str(orca))
    env_path.write_text(text, encoding="utf-8")


def install_vscode_extensions() -> None:
    code = shutil.which("code") or shutil.which("cursor")
    if not code and sys.platform == "darwin":
        desktop = Path.home() / "Desktop" / "Visual Studio Code.app/Contents/Resources/app/bin/code"
        apps = Path("/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code")
        for cand in (desktop, apps):
            if cand.is_file():
                code = str(cand)
                break
    if not code:
        warn("VS Code/Cursor CLI not found — install the recommended extensions from .vscode/extensions.json")
        return
    for ext in VSCODE_EXTS:
        log(f"VS Code extension {ext}")
        subprocess.run([code, "--install-extension", ext], check=False)


def main() -> int:
    parser = argparse.ArgumentParser(description="Bootstrap AgentStampanteU1 on macOS or Windows")
    parser.add_argument("--skip-apps", action="store_true", help="do not download OpenSCAD/Orca")
    parser.add_argument("--skip-orca", action="store_true", help="install OpenSCAD only (smaller download)")
    args = parser.parse_args()
    os.chdir(ROOT)

    uv = install_uv()
    log("Python 3.12 venv")
    _run([uv, "python", "install", "3.12"])
    if not (ROOT / ".venv").exists():
        _run([uv, "venv", "--python", "3.12", str(ROOT / ".venv")])
    py = ROOT / ".venv" / ("Scripts" if os.name == "nt" else "bin") / ("python.exe" if os.name == "nt" else "python")
    _run([uv, "pip", "install", "-p", str(py), "-e", ".[cad,dev]"])

    openscad = find_openscad()
    orca = find_orca()
    dest = apps_dir()
    dest.mkdir(parents=True, exist_ok=True)

    if not args.skip_apps:
        if openscad is None:
            log("Installing OpenSCAD (required to generate models)")
            if sys.platform == "darwin":
                openscad = install_openscad_mac(dest / "OpenSCAD.app")
            elif os.name == "nt":
                openscad = install_openscad_win(dest / "OpenSCAD")
            else:
                warn("Linux: install OpenSCAD via your package manager, then re-run doctor")
        else:
            log(f"OpenSCAD already present: {openscad}")
        if not args.skip_orca:
            if orca is None:
                log("Installing Snapmaker Orca (to open the .3mf and print)")
                if sys.platform == "darwin":
                    orca = install_orca_mac(dest / "Snapmaker Orca.app")
                elif os.name == "nt":
                    orca = install_orca_win(dest / "SnapmakerOrca")
                else:
                    warn("Linux: install Snapmaker Orca from GitHub releases")
            else:
                log(f"Snapmaker Orca already present: {orca}")

    write_env(openscad, orca)
    install_vscode_extensions()

    env = os.environ.copy()
    if openscad:
        env["OPENSCAD_PATH"] = str(openscad)
    if orca:
        env["ORCA_SLICER_BIN"] = str(orca)
    log("Doctor")
    subprocess.run([str(py), str(ROOT / "scripts" / "u1"), "doctor"], env=env, check=False)
    stl = ROOT / "artifacts" / "cube.stl"
    log("Smoke: compile + handoff")
    r = subprocess.run(
        [str(py), str(ROOT / "scripts" / "u1"), "compile", str(ROOT / "examples" / "cube.scad"), "-o", str(stl)],
        env=env,
    )
    if r.returncode == 0:
        subprocess.run(
            [str(py), str(ROOT / "scripts" / "u1"), "handoff", str(stl), "-d", str(ROOT / "artifacts" / "handoff-cube")],
            env=env,
            check=False,
        )

    log("Done.")
    if os.name == "nt":
        log(r"Activate: .venv\Scripts\activate")
    else:
        log("Activate: source .venv/bin/activate")
    log("Then: python scripts/u1 doctor")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
