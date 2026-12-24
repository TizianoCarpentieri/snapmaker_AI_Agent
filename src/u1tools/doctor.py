from __future__ import annotations

import csv
import importlib.util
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
    "image-to-3d",
    "creating-organic",
    "rodin-mcp",
    "editing-mesh",
    "inspecting-geometry",
    "validating-dfam",
    "assembling-3mf",
    "slicing-orca",
    "controlling-u1",
    "checking-environment",
    "configuring-printer",
)

RODIN_MCP_ENDPOINT = "https://api.hyper3d.com/api/mcp"

CORE_IMPORTS = ("numpy", "trimesh", "PIL", "lxml", "requests", "scipy", "rtree", "networkx")


def _run(cmd: list[str], timeout: float = 8) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)
        return p.returncode, p.stdout.strip(), p.stderr.strip()
    except OSError:
        return 127, "", "not found"
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"


def nvidia_info() -> dict[str, Any]:
    exe = shutil.which("nvidia-smi")
    if not exe and os.name == "nt":
        for folder in (Path(os.getenv("SystemRoot", r"C:\Windows")) / "System32",
                       Path(os.getenv("ProgramFiles", r"C:\Program Files")) / "NVIDIA Corporation" / "NVSMI"):
            if (folder / "nvidia-smi.exe").is_file():
                exe = str(folder / "nvidia-smi.exe")
                break
    result = {"path": exe, "devices": [], "status": "not_found"}
    if exe:
        code, out, _ = _run([exe, "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"])
        result["status"] = "unavailable" if code else "no_devices"
        if not code:
            for row in csv.reader(out.splitlines(), skipinitialspace=True):
                if len(row) == 3 and row[1].strip().isdigit() and int(row[1]) > 0:
                    result["devices"].append({"name": row[0].strip(), "vram_mib": int(row[1]),
                                              "driver": row[2].strip()})
                    result["status"] = "detected"
    return result


def _blender() -> dict | None:
    candidates = [Path(p).expanduser() for p in (os.getenv("BLENDER_BIN"), shutil.which("blender")) if p]
    if os.name == "nt":
        base = Path(os.getenv("ProgramFiles", r"C:\Program Files")) / "Blender Foundation"
        candidates.extend(sorted(base.glob("Blender */blender.exe"), reverse=True))
    elif sys.platform == "darwin":
        candidates.append(Path("/Applications/Blender.app/Contents/MacOS/Blender"))
    for path in candidates:
        if path.is_file():
            code, out, _ = _run([str(path), "--version"])
            return {"path": str(path), "ok": code == 0, "version": out.splitlines()[0] if out else None}
    return None


def _probe_p1_mv_runtime(root: Path) -> dict[str, Any]:
    """Offline probe for isolated P1 Python/PyTorch Pixal3D MV + MapAnything runtime."""
    from u1tools.cameras import ai3d_mv_cache_root, ai3d_mv_hf_home, ai3d_mv_venv_dir
    from u1tools.packs import python_in

    cache_root = ai3d_mv_cache_root(root)
    venv_dir = ai3d_mv_venv_dir(root)
    hf_home = ai3d_mv_hf_home(root)
    py = python_in(venv_dir)
    pixal_pkgs = False
    map_pkgs = False
    missing_pixal_mods: list[str] = []
    if py.is_file():
        code, out, _ = _run([
            str(py), "-c",
            "import importlib.util as u, json; "
            "mods = ('torch','triton','flex_gemm','cumesh','o_voxel','natten','pixal3d','mapanything'); "
            "print(json.dumps({m: bool(u.find_spec(m)) for m in mods}))",
        ], timeout=12)
        if code == 0 and out:
            try:
                mods = json.loads(out.splitlines()[-1])
                req_pix = ("torch", "triton", "flex_gemm", "cumesh", "o_voxel", "natten", "pixal3d")
                missing_pixal_mods = [m for m in req_pix if not mods.get(m)]
                pixal_pkgs = len(missing_pixal_mods) == 0
                map_pkgs = bool(mods.get("torch") and mods.get("mapanything"))
            except Exception:
                pass

    required_mv = (
        "ss_dec_conv3d_16l8_fp16.safetensors",
        "ss_flow_img_dit_1_3B_64_bf16_mv.safetensors",
        "shape_dec_next_dc_f16c32_fp16.safetensors",
        "slat_flow_img2shape_dit_1_3B_512_bf16_mv.safetensors",
        "slat_flow_img2shape_dit_1_3B_1024_bf16_mv.safetensors",
    )
    pixal_weights_dir = cache_root / "weights" / "pixal3d_mv"
    search_roots = [p for p in (pixal_weights_dir, hf_home) if p.is_dir()]
    found_files: set[str] = set()
    for base in search_roots:
        for f in base.rglob("*.safetensors"):
            if f.is_file() and f.stat().st_size > 1_000_000:
                found_files.add(f.name)
    missing_mv = [name for name in required_mv if name not in found_files]

    dinov3_dir = cache_root / "weights" / "dinov3_vitl16"
    dinov3_ok = (
        (dinov3_dir / "config.json").is_file()
        and any(f.stat().st_size > 500_000_000 for f in dinov3_dir.glob("*.safetensors"))
    ) or any(
        f.stat().st_size > 500_000_000
        for base in ([hf_home / "hub" / "models--camenduru--dinov3-vitl16-pretrain-lvd1689m"]
                     if (hf_home / "hub" / "models--camenduru--dinov3-vitl16-pretrain-lvd1689m").is_dir() else [])
        for f in base.rglob("*.safetensors")
    )

    map_weights_dir = cache_root / "weights" / "map_anything_apache"
    map_weights_ok = any(
        (p / "model.safetensors").is_file() and (p / "model.safetensors").stat().st_size > 1_000_000_000
        for p in (map_weights_dir,)
    ) or any(
        f.name == "model.safetensors" and f.stat().st_size > 4_000_000_000
        for base in ([hf_home / "hub" / "models--facebook--map-anything-apache"] if (hf_home / "hub" / "models--facebook--map-anything-apache").is_dir() else [])
        for f in base.rglob("model.safetensors")
    )

    return {
        "cache_dir": str(cache_root),
        "venv": str(venv_dir),
        "hf_home": str(hf_home),
        "python": str(py) if py.is_file() else None,
        "pixal3d_mv": {
            "packages": pixal_pkgs,
            "missing_modules": missing_pixal_mods,
            "weights_dir": str(pixal_weights_dir),
            "missing_weights": missing_mv,
            "dinov3_present": dinov3_ok,
        },
        "mapanything": {
            "packages": map_pkgs,
            "weights_present": map_weights_ok,
            "license": "Apache-2.0",
        },
    }


def _probe_rodin_mcp() -> dict[str, Any]:
    """Read-only local probe for Hyper3D Rodin MCP configuration and @hyper3d/cli. Never reads or exposes tokens."""
    cli_path = shutil.which("hyper3d")
    home = Path.home()
    candidates: list[Path] = []
    override = os.getenv("U1_MCP_CONFIG_PATH", "").strip()
    if override:
        candidates.extend(Path(p.strip()).expanduser() for p in override.split(os.pathsep) if p.strip())
    else:
        candidates.extend([
            home / ".gemini" / "config" / "mcp_config.json",
            home / ".gemini" / "antigravity" / "mcp_config.json",
            home / ".claude.json",
            home / ".claude" / "settings.json",
            home / ".cursor" / "mcp.json",
            home / ".codex" / "config.toml",
            home / ".config" / "Claude" / "claude_desktop_config.json",
        ])
        appdata = os.getenv("APPDATA", "").strip()
        if appdata:
            candidates.append(Path(appdata) / "Claude" / "claude_desktop_config.json")

    seen: set[str] = set()
    configs_found: list[str] = []
    for path in candidates:
        key = str(path).lower()
        if key in seen or not path.is_file():
            continue
        seen.add(key)
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        low = text.lower()
        if "api.hyper3d.com/api/mcp" in low or '"hyper3d"' in low or "[mcp_servers.hyper3d]" in low:
            configs_found.append(str(path))

    return {
        "configured": bool(configs_found or cli_path),
        "mcp_configured": bool(configs_found),
        "mcp_configs_found": configs_found,
        "cli_path": cli_path,
        "endpoint": RODIN_MCP_ENDPOINT,
        "requires_opt_in": True,
    }


def _optional_status(root: Path) -> dict:
    from u1tools import trellis
    from u1tools.packs import python_in

    env = root / ".venv-ai3d"
    py = python_in(env)
    nvidia = nvidia_info()
    nvcc = shutil.which("nvcc")
    code, version, _ = _run([nvcc, "--version"]) if nvcc else (1, "", "")
    cli = trellis.probe(trellis.binary(env))
    missing = trellis.missing_weights(env)
    pixal3d_missing = trellis.missing_model_weights(env, "pixal3d")
    direct3d_missing = trellis.missing_model_weights(env, "direct3d")
    cloud = False
    if py.is_file():
        cloud = _run([str(py), "-I", "-c",
                      "import importlib.util as u, sys; sys.exit(not all(u.find_spec(n) for n in "
                      "('PIL','rembg','onnxruntime','requests')))"])[0] == 0
    p1_mv = _probe_p1_mv_runtime(root)
    rodin_mcp = _probe_rodin_mcp()
    return {
        "nvidia": nvidia, "blender": _blender(),
        "cuda_toolkit": {"nvcc": nvcc, "version": version if code == 0 else None},
        "build123d": importlib.util.find_spec("build123d") is not None,
        "manifold3d": importlib.util.find_spec("manifold3d") is not None,
        "voxel": importlib.util.find_spec("skimage") is not None,
        "ai3d": {
            "python": str(py) if py.is_file() else None,
            "local": {"engine": "trellis2", "cli": cli, "missing_weights": missing,
                      "pixal3d_missing_weights": pixal3d_missing,
                      "direct3d_missing_weights": direct3d_missing,
                      "driver_too_old_for_prebuilt": trellis.driver_too_old(nvidia["devices"]),
                      "max_vram_mib": max((gpu["vram_mib"] for gpu in nvidia["devices"]), default=0)},
            "pixal3d_mv": {
                "cache_dir": p1_mv["cache_dir"],
                "venv": p1_mv["venv"],
                "python": p1_mv["python"],
                **p1_mv["pixal3d_mv"],
            },
            "mapanything": p1_mv["mapanything"],
            "rodin_mcp": rodin_mcp,
            "cloud": {"engine": "fal-meshy", "packages": cloud,
                      "key_configured": bool(os.getenv("FAL_KEY", "").strip()), "requires_opt_in": True},
        },
    }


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
    agents_md = (root / "AGENTS.md").is_file()
    knowledge_md = (root / "docs" / "KNOWLEDGE.md").is_file()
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

    if not agents_md:
        errors.append("AGENTS.md is missing — it is the single root entry file for LLMs")
    if not knowledge_md:
        errors.append("docs/KNOWLEDGE.md is missing — it holds universal DfAM, safety, and autonomy rules")
    if not qsg:
        warnings.append("Quick Start markdown is missing under Manual_Asset/")
    missing_skills = [k for k, ok in skills.items() if not ok]
    if missing_skills:
        errors.append("Missing project skills: " + ", ".join(missing_skills))

    scad_info = None
    if openscad is None:
        warnings.append(
            f"OpenSCAD CLI not found. {_openscad_install_hint()}. Needed for .scad files only."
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
    optional = _optional_status(root)
    ai = optional["ai3d"]
    mesh_ready = core_ok and optional["manifold3d"]
    local = ai["local"]
    local_base_ready = bool(mesh_ready and ai["python"] and local["cli"]["ok"] and local["max_vram_mib"])
    local_ready = bool(local_base_ready and not local["missing_weights"])
    if local["driver_too_old_for_prebuilt"] and not os.getenv("U1_TRELLIS_BIN") and not local["cli"]["multiview"]:
        warnings.append("The managed CUDA 13 runtime needs NVIDIA driver branch 580 or newer.")
        local_base_ready = False
        local_ready = False
    pixal3d_ready = bool(local_base_ready and local["cli"].get("models") and not local["pixal3d_missing_weights"])
    direct3d_ready = bool(local_base_ready and local["cli"].get("models") and not local["direct3d_missing_weights"])
    mv_info = ai.get("pixal3d_mv") or {}
    map_info = ai.get("mapanything") or {}
    pixal3d_mv_ready = bool(
        mesh_ready
        and local["max_vram_mib"]
        and mv_info.get("packages")
        and not mv_info.get("missing_weights")
        and mv_info.get("dinov3_present")
    )
    mapanything_ready = bool(
        core_ok and local["max_vram_mib"] and map_info.get("packages") and map_info.get("weights_present")
    )
    cloud_ready = mesh_ready and ai["cloud"]["packages"] and ai["cloud"]["key_configured"]
    rodin_info = ai.get("rodin_mcp") or {}
    rodin_ready = bool(core_ok and rodin_info.get("configured"))
    any_local_ai3d = bool(local_ready or pixal3d_ready or pixal3d_mv_ready or direct3d_ready)
    cad_ready = core_ok and (bool(scad_info and scad_info["ok"]) or optional["build123d"])
    if local["max_vram_mib"] and local["max_vram_mib"] < 24 * 1024:
        warnings.append("Below the 24 GiB target. Try --resolution 512 first. VRAM use depends on the subject.")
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
        **optional,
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
        "knowledge": {"agents_md": agents_md, "knowledge_md": knowledge_md, "quick_start_md": qsg, "skills": skills},
        "path_uv": bool(shutil.which("uv")),
        "errors": errors,
        "warnings": warnings,
        "capabilities": {
            "local_ai3d": any_local_ai3d,
            "local_gpu_vram_mib": local["max_vram_mib"],
            "cad": cad_ready,
            "cad_backends": [b for b, ok in (("openscad", bool(scad_info and scad_info["ok"])), ("build123d", optional["build123d"])) if ok],
            "image_and_mesh_verification": mesh_ready,
            "rodin_mcp": rodin_ready,
            "slicing_cli": slicing_ready,
            "slicer_gui": active_slicer_bin is not None,
        },
        "tiers": {
            "core": core_ok,
            "core_llm_cad_loop": cad_ready,
            "mesh_edit": mesh_ready,
            "mesh_voxel": mesh_ready and optional["voxel"],
            "ai3d_local": local_ready,
            "ai3d_local_multiview": local_ready and local["cli"]["multiview"],
            "ai3d_local_pixal3d": pixal3d_ready,
            "ai3d_local_pixal3d_mv": pixal3d_mv_ready,
            "ai3d_local_direct3d": direct3d_ready,
            "camera_estimator_mapanything": mapanything_ready,
            "ai3d_rodin_mcp": rodin_ready,
            "ai3d_cloud": cloud_ready,
            "slicing": slicing_ready,
            "slicer_gui": active_slicer_bin is not None,
            "printer": printer_ready,
        },
        "next": (
            "Core ready. Choose a workflow with u1 route cad|organic|photo|mesh."
            if core_ok
            else f"Fix errors (or run `{_bootstrap_cmd_hint()}`), then re-run: python scripts/u1 doctor"
        ),
    }


def main(argv: list[str] | None = None) -> int:
    return emit(collect())
