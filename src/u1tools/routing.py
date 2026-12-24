"""Route by design intent, independently of the agent or its image generator."""
from __future__ import annotations

import argparse
import os
from typing import Any

from u1tools.doctor import collect
from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root
from u1tools.profile import load_profile

ENGINES = ("trellis2", "pixal3d", "pixal3d-mv", "direct3d", "rodin-mcp", "fal-meshy")
SKILLS = {"cad": "compiling-cad", "mesh": "editing-mesh", "photo": "image-to-3d",
          "organic": "creating-organic"}


def _core_bootstrap_cmd() -> str:
    if os.name == "nt":
        return r"powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1 --skip-apps --skip-vscode"
    return "bash scripts/bootstrap.sh --skip-apps --skip-vscode"


def _action(
    action_id: str,
    label: str,
    reason: str,
    command: str | None,
    approx_download: str,
    *,
    dry_run_command: str | None = None,
    requires_confirmation: bool = True,
    blocking: bool = True,
) -> dict[str, Any]:
    return {
        "id": action_id,
        "label": label,
        "reason": reason,
        "command": command,
        "dry_run_command": dry_run_command,
        "approx_download": approx_download,
        "requires_confirmation": requires_confirmation,
        "blocking": blocking,
    }


def _collect_missing_actions(
    case: str,
    status: dict[str, Any],
    tier: str,
    views: int,
    engine: str,
    need_slice: bool,
) -> list[dict[str, Any]]:
    tiers = status.get("tiers") or {}
    profile = status.get("profile") or {}
    actions: list[dict[str, Any]] = []

    if not tiers.get("core", True):
        actions.append(_action(
            "core",
            "Core Python 3.12 environment (.venv)",
            "Core CLI dependencies are missing or incomplete.",
            _core_bootstrap_cmd(),
            "~150 MB (uv + Python 3.12 + core wheels)",
        ))

    if case == "cad":
        if not tiers.get("core_llm_cad_loop", False):
            actions.append(_action(
                "openscad",
                "OpenSCAD CLI (parametric .scad)",
                "Install at least one CAD backend: OpenSCAD for .scad files (recommended default) or build123d below.",
                "python scripts/bootstrap.py --skip-vscode",
                "~30 MB",
                blocking=True,
            ))
            actions.append(_action(
                "pack_cad",
                "Python CAD pack (build123d)",
                "Alternative Python CAD backend for .py models (requires Python 3.11-3.12).",
                "python scripts/u1 setup-pack cad",
                "~250 MB",
                dry_run_command="python scripts/u1 setup-pack cad --dry-run",
                blocking=False,
            ))
    elif case == "mesh":
        if not tiers.get("mesh_edit", False):
            actions.append(_action(
                "pack_mesh_edit",
                "Mesh editing pack (manifold3d + scikit-image)",
                "Required for CPU mesh repair, booleans, splitting, and voxel remeshing.",
                "python scripts/u1 setup-pack mesh-edit",
                "~80 MB",
                dry_run_command="python scripts/u1 setup-pack mesh-edit --dry-run",
            ))
        elif tiers.get("mesh_voxel") is False:
            actions.append(_action(
                "pack_mesh_voxel",
                "Optional voxel remesh support (scikit-image)",
                "Core CPU mesh edits are ready; install mesh-edit only if voxel remeshing is needed.",
                "python scripts/u1 setup-pack mesh-edit",
                "~60 MB",
                dry_run_command="python scripts/u1 setup-pack mesh-edit --dry-run",
                blocking=False,
            ))
    else:
        ai3d = status.get("ai3d") or {}
        if engine == "rodin-mcp":
            if not tiers.get("ai3d_rodin_mcp", False):
                actions.append(_action(
                    "rodin_mcp_setup",
                    "Configure Hyper3D Rodin MCP (or @hyper3d/cli)",
                    "Hyper3D Rodin MCP server (https://api.hyper3d.com/api/mcp) or @hyper3d/cli was not detected "
                    "in local harness configs. Guide the user to add the Streamable HTTP MCP server and sign in "
                    "via OAuth, or install `@hyper3d/cli` (`npm i -g @hyper3d/cli` + `hyper3d auth`).",
                    None,
                    "0 MB (MCP OAuth server) or ~15 MB (@hyper3d/cli)",
                ))
        elif engine == "fal-meshy":
            if not tiers.get("ai3d_cloud", False):
                cloud = ai3d.get("cloud") or {}
                if not cloud.get("packages", False):
                    actions.append(_action(
                        "pack_ai3d_cloud",
                        "Opt-in cloud worker (rembg + fal client)",
                        "Required for paid fal.ai/Meshy reconstruction (also downloads ~170 MB ISNet on first cutout).",
                        "python scripts/u1 setup-pack ai3d-cloud",
                        "~120 MB packages (+ ~170 MB ISNet on first cutout)",
                        dry_run_command="python scripts/u1 setup-pack ai3d-cloud --dry-run",
                    ))
                if not cloud.get("key_configured", False):
                    actions.append(_action(
                        "fal_key",
                        "Configure private FAL_KEY in .env",
                        "Paid fal.ai/Meshy jobs require your private FAL_KEY in .env (gitignored) and per-job cost approval.",
                        None,
                        "0 MB (local secret)",
                    ))
        elif engine == "pixal3d":
            if views > 1:
                actions.append(_action(
                    "pixal3d_single_view",
                    "Pixal3D C++ supports 1 front view only",
                    "Use 1 front photo with --engine pixal3d, or switch to --engine pixal3d-mv / trellis2 for multi-view workflows.",
                    None,
                    "0 MB",
                    requires_confirmation=False,
                ))
            elif not tiers.get(tier, False):
                actions.append(_action(
                    "pixal3d_weights",
                    "Local Pixal3D GGUF weights + --model runtime",
                    "Pixal3D requires a trellis-cli build supporting --model and the 4 Pixal3D GGUF weights (~8.24 GB).",
                    "python scripts/u1 setup-pack ai3d-local --multiview",
                    "~8.24 GB Pixal3D weights (+ shared TRELLIS decoders)",
                    dry_run_command="python scripts/u1 setup-pack ai3d-local --multiview --dry-run",
                ))
        elif engine == "pixal3d-mv":
            if views < 2:
                actions.append(_action(
                    "pixal3d_mv_needs_multiview",
                    "Pixal3D MV requires 3 or 4 posed views",
                    "Pass --views 3 or 4 with --engine pixal3d-mv, or use --engine pixal3d for a single front photo.",
                    None,
                    "0 MB",
                    requires_confirmation=False,
                ))
            elif not tiers.get(tier, False):
                actions.append(_action(
                    "pixal3d_mv_runtime",
                    "Native Pixal3D Multi-View PyTorch runtime + shape-only weights",
                    "Requires isolated PyTorch CUDA venv + TencentARC/Pixal3D MV shape-only safetensors (MIT) + DINOv3 (Meta DINOv3 License).",
                    None,
                    "~18.8 GB shape-only MV weights + ~4-5 GB PyTorch CUDA runtime",
                ))
            if not tiers.get("camera_estimator_mapanything", False):
                actions.append(_action(
                    "mapanything_apache",
                    "Optional camera pose estimator (facebook/map-anything-apache)",
                    "Only needed for unposed photos without known/turnaround cameras (Apache-2.0, ~4.91 GB).",
                    None,
                    "~4.91 GB",
                    blocking=False,
                ))
        elif engine == "direct3d":
            if not tiers.get(tier, False):
                actions.append(_action(
                    "direct3d_weights",
                    "Local Direct3D-V3 GGUF weights + --model runtime",
                    "Direct3D-V3 requires a trellis-cli build supporting --model and the 4 Direct3D-V3 GGUF weights (~10.8 GB).",
                    "python scripts/u1 setup-pack ai3d-local --multiview",
                    "~10.8 GB Direct3D-V3 weights (+ shared BiRefNet)",
                    dry_run_command="python scripts/u1 setup-pack ai3d-local --multiview --dry-run",
                ))
        else:
            if not tiers.get(tier, False):
                local = ai3d.get("local") or {}
                if views > 1:
                    actions.append(_action(
                        "pack_ai3d_local_multiview",
                        "Local TRELLIS.2 multi-view build + GGUF weights",
                        "Multi-view local reconstruction requires building pinned trellis-cli with --view "
                        "(Git, CMake, Ninja, CUDA nvcc, C++ compiler) and shape-only GGUF weights.",
                        "python scripts/u1 setup-pack ai3d-local --multiview",
                        "~10.4 GB weights (reused if cached) + CUDA/C++ source build",
                        dry_run_command="python scripts/u1 setup-pack ai3d-local --multiview --dry-run",
                    ))
                else:
                    if "max_vram_mib" in local and not local.get("max_vram_mib"):
                        reason = (
                            "No NVIDIA GPU detected on this PC. Local TRELLIS.2 requires a CUDA GPU "
                            "(target 24 GB VRAM) — run on your GPU PC or use opt-in --engine rodin-mcp / fal-meshy."
                        )
                    elif local.get("driver_too_old_for_prebuilt"):
                        reason = (
                            "NVIDIA driver branch 580+ is required for the prebuilt CUDA 13 runtime "
                            "(or build from source / set U1_TRELLIS_BIN)."
                        )
                    else:
                        reason = "Local TRELLIS.2 runtime and shape-only GGUF weights are not installed yet."
                    actions.append(_action(
                        "pack_ai3d_local",
                        "Local TRELLIS.2 runtime + GGUF weights",
                        reason,
                        "python scripts/u1 setup-pack ai3d-local",
                        "~11.1 GB (~715 MB runtime + ~10.35 GB GGUF weights)",
                        dry_run_command="python scripts/u1 setup-pack ai3d-local --dry-run",
                    ))

    if need_slice and not tiers.get("slicing", False):
        slicer = status.get("slicer")
        profile_id = str(profile.get("id") or "snapmaker-u1").lower()
        preferred = "snapmaker-orca" if "snapmaker" in profile_id else "orcaslicer"
        if isinstance(slicer, dict) and slicer.get("cli_slice_capable"):
            actions.append(_action(
                "slicer_profiles",
                "Flatten local slicer JSON profiles",
                "CLI-capable slicer detected, but headless slicing (u1 slice / compare-slices) needs flattened JSON profiles.",
                "python scripts/u1 profiles sync",
                "0 MB (local profile sync)",
                dry_run_command="python scripts/u1 profiles list",
            ))
        else:
            actions.append(_action(
                "slicer",
                f"CLI-capable slicer ({preferred})",
                "Required to compute print time and filament grams via u1 slice / u1 compare-slices (Level 1/2).",
                f"python scripts/bootstrap.py --skip-openscad --skip-vscode --install-slicer {preferred}",
                "~200 MB",
            ))

    if not profile.get("configured", False):
        actions.append(_action(
            "printer_profile",
            "Configure active printer profile (.u1/profile.json)",
            "No local printer profile configured yet (defaulting to Snapmaker U1). Run discovery before first design.",
            "python scripts/u1 discover",
            "0 MB (read-only local check)",
            requires_confirmation=False,
            blocking=False,
        ))

    return actions


def route(
    case: str,
    status: dict[str, Any],
    views: int = 1,
    engine: str = "trellis2",
    need_slice: bool = False,
) -> dict[str, Any]:
    tiers = status["tiers"]
    skill = SKILLS[case]
    if case == "cad":
        pack, tier, commands = "cad", "core_llm_cad_loop", ["compile"]
    elif case == "mesh":
        pack, tier, commands = "mesh-edit", "mesh_edit", ["mesh"]
    else:
        cloud = engine == "fal-meshy"
        rodin = engine == "rodin-mcp"
        if rodin:
            pack, tier, skill = "rodin-mcp", "ai3d_rodin_mcp", "rodin-mcp"
        elif cloud:
            pack, tier = "ai3d-cloud", "ai3d_cloud"
        elif engine == "pixal3d":
            pack, tier = "ai3d-local", "ai3d_local_pixal3d"
        elif engine == "pixal3d-mv":
            pack, tier = "ai3d-local", "ai3d_local_pixal3d_mv"
        elif engine == "direct3d":
            pack, tier = "ai3d-local", "ai3d_local_direct3d"
        else:
            pack, tier = "ai3d-local", ("ai3d_local_multiview" if views > 1 else "ai3d_local")
        if rodin:
            commands = (
                ["concept", "approve 2D image", "detailed plan & consent", "rodin-mcp generate", "mesh repair/base"]
                if case == "organic"
                else ["detailed plan & consent", "rodin-mcp generate", "mesh repair/base"]
            )
        else:
            commands = ["concept", "approve 2D image", "photo"] if case == "organic" else ["photo"]
    if pack == "rodin-mcp":
        setup = "Configure Hyper3D Rodin MCP (https://api.hyper3d.com/api/mcp) or @hyper3d/cli — see skills/rodin-mcp/SKILL.md"
    else:
        setup = f"u1 setup-pack {pack}" + (" --multiview" if tier in {"ai3d_local_multiview", "ai3d_local_pixal3d", "ai3d_local_direct3d"} else "")
    core_ok = bool(tiers.get("core", True))
    workflow_ready = (
        bool(tiers.get(tier, False))
        and not (engine == "pixal3d" and views > 1)
        and not (engine == "pixal3d-mv" and views < 2)
    )
    slicing_ready = bool(tiers.get("slicing", False))
    ready = bool(core_ok and workflow_ready and (slicing_ready if need_slice else True))
    missing_actions = _collect_missing_actions(case, status, tier, views, engine, need_slice)
    confirmation_required = any(a["requires_confirmation"] for a in missing_actions)

    if ready and not missing_actions:
        next_hint = "Environment ready for this task. Proceed with the workflow skill."
    elif ready:
        next_hint = (
            "Workflow ready. Check optional items in missing_actions and ask user approval "
            "before downloading any optional pack."
        )
    else:
        next_hint = (
            "Missing required dependencies (see missing_actions). Run any dry_run_command first, "
            "explain what is missing and the approximate download size to the user, "
            "and wait for explicit approval before installing."
        )

    return {
        "ok": True, "tool": "u1-route", "case": case,
        "skill": f"skills/{skill}/SKILL.md", "pack": pack, "setup": setup,
        "required_tier": tier, "ready": ready,
        "need_slice": need_slice, "slicing_ready": slicing_ready,
        "profile_configured": status["profile"]["configured"],
        "missing_actions": missing_actions,
        "confirmation_required_before_install": confirmation_required,
        "next": next_hint,
        "level_0": commands + ["preview", "dfam", "visual approval", "handoff"],
        "opt_in": ["slice", "check-gcode", "printer upload (print=false)"],
        "level_2": ["printer preflight", "human confirmation", "printer start"],
        "autonomy_level": status["profile"]["autonomy_level"],
        **({"engine": engine, "views": views, "paid_cloud": engine in {"fal-meshy", "rodin-mcp"},
            "cloud_available": tiers.get("ai3d_cloud", False),
            "rodin_mcp_available": tiers.get("ai3d_rodin_mcp", False),
            "automatic_fallback": False}
           if case in {"photo", "organic"} else {}),
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="u1 route")
    p.add_argument("case", choices=SKILLS)
    p.add_argument("--views", type=int, choices=(1, 3, 4), default=1)
    p.add_argument("--engine", choices=ENGINES, default="trellis2")
    p.add_argument(
        "--need-slice",
        action="store_true",
        help="also require CLI slicer + flattened profiles (print time/grams or Level 1/2)",
    )
    args = p.parse_args(argv)
    return emit(route(args.case, collect(), args.views, args.engine, need_slice=args.need_slice))


def concept(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="u1 concept", description="Prepare a brief for the agent's image generator")
    p.add_argument("description")
    args = p.parse_args(argv)
    root = repo_root()
    load_dotenv(root)
    profile, configured, _ = load_profile(root)
    if not args.description.strip():
        return emit({"ok": False, "error": "A description is required."})
    wall = max(profile.min_wall_mm, 2 * profile.nozzle_mm)
    return emit({
        "ok": True, "tool": "u1-concept", "profile_configured": configured, "printer": profile.name,
        "prompt": (
            f"Design an original sculpture of {args.description.strip()}. Give it a distinctive silhouette, "
            "intentional negative space, a clear focal point and a rhythm of broad planes and crisp relief. "
            "Show one complete object in a three-quarter view, generous margin, neutral backdrop, diffuse "
            "raking light, matte clay. No text, props, floor shadows, collage or painted-on detail. "
            "Make the form readable in monochrome. Give it a stable, discreet flat base. "
            f"At print scale allow at least {wall:g} mm walls. Thicken fragile connections or design "
            "delicate elements as separate keyed inserts."
        ),
        "next": "Generate the image with the agent's image tool. Show it and obtain explicit approval. "
                "Use u1 photo IMAGE --concept --height-mm H -d DIR --dry-run to identify the approved file.",
    })
