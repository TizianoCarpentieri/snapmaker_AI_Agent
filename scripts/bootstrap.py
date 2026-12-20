#!/usr/bin/env python3
"""Cross-platform bootstrap: Python 3.12 venv, OpenSCAD, and multi-slicer detection.

Stdlib only so it runs on a fresh clone (Windows, macOS, Linux) before the venv exists.
Lightweight by default: installs Python 3.12 + dependencies + OpenSCAD, detects already
installed slicers, and only downloads a slicer when explicitly requested (--install-slicer).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

OPENSCAD_SNAPSHOT_INDEX = "https://files.openscad.org/snapshots/"
OPENSCAD_STABLE_MAC = "https://files.openscad.org/OpenSCAD-2021.01.dmg"
OPENSCAD_STABLE_WIN = "https://files.openscad.org/OpenSCAD-2021.01-x86-64.zip"

SNAPMAKER_ORCA_REPO = "Snapmaker/OrcaSlicer"
SNAPMAKER_ORCA_FALLBACK_MAC = (
    "https://github.com/Snapmaker/OrcaSlicer/releases/download/V2.3.6/Snapmaker_Orca_Mac_universal_V2.3.6.dmg"
)
SNAPMAKER_ORCA_FALLBACK_WIN = (
    "https://github.com/Snapmaker/OrcaSlicer/releases/download/V2.3.6/Snapmaker_Orca_Windows_V2.3.6_portable.zip"
)

ORCASLICER_REPO = "SoftFever/OrcaSlicer"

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
        Path(os.environ.get("USERPROFILE", str(home))) / ".cargo" / "bin" / "uv.exe",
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


def _http_get_text(url: str, timeout: int = 15) -> str:
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": "AgentStampanteU1-bootstrap"})
    with urllib.request.urlopen(req, context=ctx, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    log(f"Downloading {url}")
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": "AgentStampanteU1-bootstrap"})
    with urllib.request.urlopen(req, context=ctx, timeout=600) as resp, dest.open("wb") as out:
        shutil.copyfileobj(resp, out)


def download_first_available(urls: list[str], dest: Path) -> str:
    last_err: Exception | None = None
    for url in urls:
        try:
            download(url, dest)
            return url
        except Exception as exc:
            warn(f"Download failed for {url}: {exc}")
            last_err = exc
    raise SystemExit(f"All download candidates failed: {last_err}")


def resolve_openscad_urls(platform_name: str | None = None) -> list[str]:
    plat = platform_name or ("win" if os.name == "nt" else ("mac" if sys.platform == "darwin" else "linux"))
    urls: list[str] = []
    if plat == "mac":
        pattern = r'href="(OpenSCAD-\d{4}\.\d{2}\.\d{2}\.dmg)"'
        fallback = OPENSCAD_STABLE_MAC
    elif plat == "win":
        pattern = r'href="(OpenSCAD-\d{4}\.\d{2}\.\d{2}-x86-64\.zip)"'
        fallback = OPENSCAD_STABLE_WIN
    else:
        return []
    try:
        html = _http_get_text(OPENSCAD_SNAPSHOT_INDEX, timeout=12)
        matches = sorted(set(re.findall(pattern, html)), reverse=True)
        for name in matches[:2]:
            urls.append(OPENSCAD_SNAPSHOT_INDEX + name)
    except Exception as exc:
        warn(f"Could not query OpenSCAD snapshot index ({exc}); using stable fallback.")
    urls.append(fallback)
    return urls


def resolve_github_release_urls(
    repo: str,
    required_substrings: tuple[str, ...],
    fallback: str | None = None,
) -> list[str]:
    urls: list[str] = []
    api_url = f"https://api.github.com/repos/{repo}/releases/latest"
    try:
        data = json.loads(_http_get_text(api_url, timeout=12))
        for asset in data.get("assets") or []:
            name = str(asset.get("name", "")).lower()
            dl = str(asset.get("browser_download_url", ""))
            if dl and all(sub.lower() in name for sub in required_substrings):
                urls.append(dl)
    except Exception as exc:
        warn(f"Could not query GitHub releases for {repo} ({exc}).")
    if fallback and fallback not in urls:
        urls.append(fallback)
    return urls


def _run(cmd: list[str], **kw) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=True, text=True, **kw)


def install_openscad_mac(dest_app: Path) -> Path:
    dmg = Path(tempfile.gettempdir()) / "OpenSCAD-bootstrap.dmg"
    download_first_available(resolve_openscad_urls("mac"), dmg)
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
    download_first_available(resolve_openscad_urls("win"), zpath)
    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zpath) as z:
        z.extractall(dest_dir)
    hits = sorted(dest_dir.glob("**/openscad.exe"))
    if not hits:
        raise SystemExit("OpenSCAD zip extracted but openscad.exe not found")
    return hits[0]


def install_slicer_mac(slicer_type: str, dest_dir: Path) -> Path:
    if slicer_type == "snapmaker-orca":
        urls = resolve_github_release_urls(SNAPMAKER_ORCA_REPO, ("mac", ".dmg"), SNAPMAKER_ORCA_FALLBACK_MAC)
        app_name = "Snapmaker Orca.app"
        exe_name = "Snapmaker_Orca"
    else:
        urls = resolve_github_release_urls(ORCASLICER_REPO, ("mac", ".dmg"))
        app_name = "OrcaSlicer.app"
        exe_name = "OrcaSlicer"
    if not urls:
        raise SystemExit(f"No macOS download URL found for {slicer_type}")
    dmg = Path(tempfile.gettempdir()) / f"{slicer_type}-bootstrap.dmg"
    download_first_available(urls, dmg)
    listing = subprocess.check_output(["hdiutil", "attach", "-nobrowse", "-readonly", str(dmg)], text=True)
    mnt = listing.strip().splitlines()[-1].split("\t")[-1].strip()
    dest_app = dest_dir / app_name
    try:
        src = Path(mnt) / app_name
        if not src.exists():
            apps_in_dmg = list(Path(mnt).glob("*.app"))
            if not apps_in_dmg:
                raise SystemExit(f"No .app bundle found inside {dmg}")
            src = apps_in_dmg[0]
            dest_app = dest_dir / src.name
        if dest_app.exists():
            shutil.rmtree(dest_app)
        shutil.copytree(src, dest_app)
    finally:
        subprocess.run(["hdiutil", "detach", mnt], check=False, capture_output=True)
    subprocess.run(["xattr", "-cr", str(dest_app)], check=False)
    cand = dest_app / "Contents" / "MacOS" / exe_name
    if cand.is_file():
        return cand
    bins = [p for p in (dest_app / "Contents" / "MacOS").iterdir() if p.is_file()]
    if not bins:
        raise SystemExit(f"Installed {dest_app} but no executable found")
    return bins[0]


def install_slicer_win(slicer_type: str, dest_dir: Path) -> Path:
    if slicer_type == "snapmaker-orca":
        urls = resolve_github_release_urls(SNAPMAKER_ORCA_REPO, ("win", "portable", ".zip"), SNAPMAKER_ORCA_FALLBACK_WIN)
        names = ("Snapmaker_Orca.exe", "snapmaker-orca.exe", "orca-slicer.exe", "OrcaSlicer.exe")
    else:
        urls = resolve_github_release_urls(ORCASLICER_REPO, ("win", "portable", ".zip"))
        names = ("orca-slicer.exe", "OrcaSlicer.exe")
    if not urls:
        raise SystemExit(f"No Windows portable zip URL found for {slicer_type}")
    zpath = Path(tempfile.gettempdir()) / f"{slicer_type}-bootstrap.zip"
    download_first_available(urls, zpath)
    target = dest_dir / ("SnapmakerOrca" if slicer_type == "snapmaker-orca" else "OrcaSlicer")
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zpath) as z:
        z.extractall(target)
    for name in names:
        hits = sorted(target.glob(f"**/{name}"))
        if hits:
            return hits[0]
    raise SystemExit(f"{slicer_type} zip extracted but executable not found")


def _linux_openscad_hint() -> str:
    if shutil.which("apt-get"):
        return "sudo apt-get update && sudo apt-get install -y openscad"
    if shutil.which("dnf"):
        return "sudo dnf install -y openscad"
    if shutil.which("pacman"):
        return "sudo pacman -S openscad"
    if shutil.which("flatpak"):
        return "flatpak install flathub org.openscad.OpenSCAD"
    return "Install OpenSCAD from https://openscad.org/downloads.html"


def find_openscad(apps: Path | None = None) -> Path | None:
    env = os.environ.get("OPENSCAD_PATH")
    if env and Path(env).expanduser().is_file():
        return Path(env).expanduser()
    for name in ("openscad", "OpenSCAD", "openscad.exe"):
        w = shutil.which(name)
        if w:
            return Path(w)
    apps = apps or apps_dir()
    pf = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
    pf86 = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
    candidates = [
        Path("/Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD"),
        Path("/Applications/OpenSCAD-nightly.app/Contents/MacOS/OpenSCAD"),
        Path.home() / "Applications/OpenSCAD.app/Contents/MacOS/OpenSCAD",
        Path.home() / "Applications/OpenSCAD-nightly.app/Contents/MacOS/OpenSCAD",
        apps / "OpenSCAD.app" / "Contents" / "MacOS" / "OpenSCAD",
        apps / "OpenSCAD" / "openscad.exe",
        pf / "OpenSCAD" / "openscad.exe",
        pf86 / "OpenSCAD" / "openscad.exe",
        Path("/usr/bin/openscad"),
        Path("/usr/local/bin/openscad"),
    ]
    for p in candidates:
        if p.is_file():
            return p
    if apps.is_dir():
        pattern = "**/openscad.exe" if os.name == "nt" else "**/OpenSCAD"
        hits = sorted(apps.glob(pattern))
        for hit in hits:
            if hit.is_file():
                return hit
    return None


def detect_slicers(apps: Path | None = None) -> dict[str, Path]:
    """Detect all installed 3D slicers without downloading anything."""
    apps = apps or apps_dir()
    home = Path.home()
    pf = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
    pf86 = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
    local = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))

    specs: dict[str, tuple[tuple[str, ...], list[Path], tuple[str, ...]]] = {
        "snapmaker-orca": (
            ("Snapmaker_Orca", "snapmaker-orca", "Snapmaker_Orca.exe", "snapmaker-orca.exe"),
            [
                Path("/Applications/Snapmaker Orca.app/Contents/MacOS/Snapmaker_Orca"),
                home / "Applications/Snapmaker Orca.app/Contents/MacOS/Snapmaker_Orca",
                apps / "Snapmaker Orca.app" / "Contents" / "MacOS" / "Snapmaker_Orca",
                pf / "Snapmaker Orca" / "Snapmaker_Orca.exe",
                pf / "Snapmaker Orca" / "snapmaker-orca.exe",
                local / "Programs" / "Snapmaker Orca" / "Snapmaker_Orca.exe",
                local / "Programs" / "Snapmaker Orca" / "snapmaker-orca.exe",
            ],
            ("Snapmaker_Orca.exe", "snapmaker-orca.exe"),
        ),
        "orcaslicer": (
            ("orca-slicer", "orcaslicer", "OrcaSlicer", "orca-slicer.exe", "OrcaSlicer.exe"),
            [
                Path("/Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer"),
                home / "Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer",
                apps / "OrcaSlicer.app" / "Contents" / "MacOS" / "OrcaSlicer",
                pf / "OrcaSlicer" / "orca-slicer.exe",
                pf / "OrcaSlicer" / "OrcaSlicer.exe",
                local / "Programs" / "OrcaSlicer" / "orca-slicer.exe",
            ],
            ("orca-slicer.exe", "OrcaSlicer.exe"),
        ),
        "bambu-studio": (
            ("bambu-studio", "BambuStudio", "bambu-studio.exe"),
            [
                Path("/Applications/BambuStudio.app/Contents/MacOS/BambuStudio"),
                home / "Applications/BambuStudio.app/Contents/MacOS/BambuStudio",
                pf / "Bambu Studio" / "bambu-studio.exe",
            ],
            ("bambu-studio.exe",),
        ),
        "prusaslicer": (
            ("prusa-slicer", "prusaslicer", "prusa-slicer-console.exe", "prusa-slicer.exe"),
            [
                Path("/Applications/Original Prusa Drivers/PrusaSlicer.app/Contents/MacOS/PrusaSlicer"),
                Path("/Applications/PrusaSlicer.app/Contents/MacOS/PrusaSlicer"),
                pf / "Prusa3D" / "PrusaSlicer" / "prusa-slicer-console.exe",
                pf / "Prusa3D" / "PrusaSlicer" / "prusa-slicer.exe",
                pf86 / "Prusa3D" / "PrusaSlicer" / "prusa-slicer.exe",
            ],
            ("prusa-slicer-console.exe", "prusa-slicer.exe"),
        ),
        "cura": (
            ("cura", "UltiMaker-Cura", "UltiMaker-Cura.exe", "Cura.exe"),
            [
                Path("/Applications/UltiMaker Cura.app/Contents/MacOS/UltiMaker-Cura"),
                pf / "UltiMaker Cura" / "UltiMaker-Cura.exe",
            ],
            ("UltiMaker-Cura.exe", "Cura.exe"),
        ),
    }

    found: dict[str, Path] = {}
    env_orca = os.environ.get("ORCA_SLICER_BIN")
    if env_orca and Path(env_orca).expanduser().is_file():
        p = Path(env_orca).expanduser()
        key = "snapmaker-orca" if "snapmaker" in str(p).lower() else "orcaslicer"
        found[key] = p

    for slicer_id, (which_names, paths, win_globs) in specs.items():
        if slicer_id in found:
            continue
        for wname in which_names:
            w = shutil.which(wname)
            if w:
                found[slicer_id] = Path(w)
                break
        if slicer_id in found:
            continue
        for cand in paths:
            if cand.is_file():
                found[slicer_id] = cand
                break
        if slicer_id not in found and os.name == "nt" and apps.is_dir():
            for gname in win_globs:
                hits = sorted(apps.glob(f"**/{gname}"))
                if hits:
                    found[slicer_id] = hits[0]
                    break
    return found


def upsert_env_text(text: str, key: str, value: str) -> str:
    """Insert or update KEY=VALUE in .env text, uncommenting `# KEY=...` templates."""
    formatted = f'{key}="{value}"' if (" " in value and not (value.startswith('"') and value.endswith('"'))) else f"{key}={value}"
    active_re = re.compile(rf"^\s*{re.escape(key)}\s*=")
    commented_re = re.compile(rf"^\s*#\s*{re.escape(key)}\s*=")

    lines = text.splitlines()
    for idx, raw in enumerate(lines):
        if active_re.match(raw):
            lines[idx] = formatted
            return "\n".join(lines) + "\n"
    for idx, raw in enumerate(lines):
        if commented_re.match(raw):
            lines[idx] = formatted
            return "\n".join(lines) + "\n"
    if lines and lines[-1].strip():
        lines.append(formatted)
    elif lines:
        lines[-1] = formatted
    else:
        lines = [formatted]
    return "\n".join(lines) + "\n"


def write_env(
    openscad: Path | None,
    slicer: Path | None,
    *,
    slicer_type: str | None = None,
    root: Path | None = None,
) -> Path:
    base = root or ROOT
    env_path = base / ".env"
    example = base / ".env.example"
    if not env_path.exists() and example.exists():
        env_path.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
        log("Wrote .env from .env.example")
    if not env_path.exists():
        env_path.write_text("", encoding="utf-8")
    text = env_path.read_text(encoding="utf-8")
    if openscad:
        text = upsert_env_text(text, "OPENSCAD_PATH", str(openscad))
    if slicer:
        text = upsert_env_text(text, "SLICER_BIN", str(slicer))
        if slicer_type in {"snapmaker-orca", "orcaslicer", None}:
            text = upsert_env_text(text, "ORCA_SLICER_BIN", str(slicer))
    env_path.write_text(text, encoding="utf-8")
    return env_path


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
    parser = argparse.ArgumentParser(description="Bootstrap 3D Printer AI Agent (macOS / Windows / Linux)")
    parser.add_argument("--skip-apps", action="store_true", help="do not download OpenSCAD or any slicer")
    parser.add_argument("--skip-openscad", action="store_true", help="do not download OpenSCAD")
    parser.add_argument("--pack", action="append", default=[], choices=("cad", "mesh-edit", "ai3d-local", "ai3d-cloud"),
                        help="additional pack to install via u1 setup-pack (repeatable)")
    parser.add_argument("--skip-orca", action="store_true", help="(default) do not download Snapmaker Orca")
    parser.add_argument(
        "--with-orca",
        action="store_true",
        help="download and install Snapmaker Orca if missing",
    )
    parser.add_argument(
        "--install-slicer",
        choices=("snapmaker-orca", "orcaslicer"),
        default=None,
        help="download and install the chosen slicer if not already present",
    )
    parser.add_argument("--skip-vscode", action="store_true", help="skip VS Code extension installation")
    args = parser.parse_args()
    os.chdir(ROOT)

    uv = install_uv()
    log("Python 3.12 venv")
    _run([uv, "python", "install", "3.12"])
    if not (ROOT / ".venv").exists():
        _run([uv, "venv", "--python", "3.12", str(ROOT / ".venv")])
    py = ROOT / ".venv" / ("Scripts" if os.name == "nt" else "bin") / ("python.exe" if os.name == "nt" else "python")
    _run([uv, "pip", "install", "-p", str(py), "-e", ".[dev]"])
    for pack in dict.fromkeys(args.pack):
        log(f"Installing optional pack {pack}")
        _run([str(py), str(ROOT / "scripts" / "u1"), "setup-pack", pack])

    dest = apps_dir()
    dest.mkdir(parents=True, exist_ok=True)
    openscad = find_openscad(dest)
    slicers = detect_slicers(dest)

    if not args.skip_apps:
        if not args.skip_openscad:
            if openscad is None:
                log("Installing OpenSCAD for parametric CAD")
                if sys.platform == "darwin":
                    openscad = install_openscad_mac(dest / "OpenSCAD.app")
                elif os.name == "nt":
                    openscad = install_openscad_win(dest / "OpenSCAD")
                else:
                    warn(f"Linux: install OpenSCAD manually ({_linux_openscad_hint()}), then re-run doctor")
            else:
                log(f"OpenSCAD already present: {openscad}")

        want_slicer = args.install_slicer or ("snapmaker-orca" if args.with_orca and not args.skip_orca else None)
        if want_slicer:
            if want_slicer in slicers:
                log(f"{want_slicer} already present: {slicers[want_slicer]}")
            else:
                log(f"Installing {want_slicer}")
                if sys.platform == "darwin":
                    slicers[want_slicer] = install_slicer_mac(want_slicer, dest)
                elif os.name == "nt":
                    slicers[want_slicer] = install_slicer_win(want_slicer, dest)
                else:
                    warn(f"Linux: install {want_slicer} from its GitHub Releases AppImage/Flatpak.")

    if slicers:
        log("Detected slicers: " + ", ".join(f"{k}={v}" for k, v in slicers.items()))
    else:
        log("No slicer detected yet. Run `python scripts/u1 discover` or pass `--install-slicer snapmaker-orca`.")

    primary_type = next(
        (k for k in ("snapmaker-orca", "orcaslicer", "bambu-studio", "prusaslicer", "cura") if k in slicers),
        None,
    )
    primary_bin = slicers.get(primary_type) if primary_type else None
    write_env(openscad, primary_bin, slicer_type=primary_type)

    if not args.skip_vscode:
        install_vscode_extensions()

    env = os.environ.copy()
    if openscad:
        env["OPENSCAD_PATH"] = str(openscad)
    if primary_bin:
        env["SLICER_BIN"] = str(primary_bin)
        if primary_type in {"snapmaker-orca", "orcaslicer"}:
            env["ORCA_SLICER_BIN"] = str(primary_bin)

    log("Doctor")
    subprocess.run([str(py), str(ROOT / "scripts" / "u1"), "doctor"], env=env, check=False)
    log("Discover")
    subprocess.run([str(py), str(ROOT / "scripts" / "u1"), "discover"], env=env, check=False)

    if openscad:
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
    log("Next: python scripts/u1 discover  (or ask your AI agent to configure your printer)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
