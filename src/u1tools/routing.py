"""Route by design intent, independently of the agent or its image generator."""
from __future__ import annotations

import argparse

from u1tools.doctor import collect
from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root
from u1tools.profile import load_profile

ENGINES = ("trellis2", "fal-meshy")
SKILLS = {"cad": "compiling-cad", "mesh": "editing-mesh", "photo": "image-to-3d",
          "organic": "creating-organic"}


def route(case: str, status: dict, views: int = 1, engine: str = "trellis2") -> dict:
    tiers = status["tiers"]
    skill = SKILLS[case]
    if case == "cad":
        pack, tier, commands = "cad", "core_llm_cad_loop", ["compile"]
    elif case == "mesh":
        pack, tier, commands = "mesh-edit", "mesh_edit", ["mesh"]
    else:
        cloud = engine == "fal-meshy"
        pack = "ai3d-cloud" if cloud else "ai3d-local"
        tier = "ai3d_cloud" if cloud else ("ai3d_local_multiview" if views > 1 else "ai3d_local")
        commands = ["concept", "approve 2D image", "photo"] if case == "organic" else ["photo"]
    setup = f"u1 setup-pack {pack}" + (" --multiview" if tier == "ai3d_local_multiview" else "")
    return {
        "ok": True, "tool": "u1-route", "case": case,
        "skill": f"skills/{skill}/SKILL.md", "pack": pack, "setup": setup,
        "required_tier": tier, "ready": tiers[tier], "profile_configured": status["profile"]["configured"],
        "level_0": commands + ["preview", "dfam", "visual approval", "handoff"],
        "opt_in": ["slice", "check-gcode", "printer upload (print=false)"],
        "level_2": ["printer preflight", "human confirmation", "printer start"],
        "autonomy_level": status["profile"]["autonomy_level"],
        **({"engine": engine, "views": views, "paid_cloud": engine == "fal-meshy",
            "cloud_available": tiers["ai3d_cloud"], "automatic_fallback": False}
           if case in {"photo", "organic"} else {}),
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="u1 route")
    p.add_argument("case", choices=SKILLS)
    p.add_argument("--views", type=int, choices=(1, 3, 4), default=1)
    p.add_argument("--engine", choices=ENGINES, default="trellis2")
    args = p.parse_args(argv)
    return emit(route(args.case, collect(), args.views, args.engine))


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
