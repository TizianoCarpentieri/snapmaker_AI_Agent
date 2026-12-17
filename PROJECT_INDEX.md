# Entry Map — snapmaker_AI_Agent

Quick map of `snapmaker_AI_Agent` (v0.2.0), an open, harness-agnostic **Agent Toolkit** for 3D printing. Read [AGENTS.md](AGENTS.md) first, then open only the source needed for the current task.

## Choose a workflow

Run `python scripts/u1 doctor`, then `python scripts/u1 route CASE`. A successful lookup returns `ready` for this PC. Setup is explicit via `python scripts/u1 setup-pack PACK`. Use [the installation and RTX 3090 checklist](docs/REQUIREMENTS.md) before downloading any models.

| Intent / CASE | Skill | Entry command | Dependencies |
| --- | --- | --- | --- |
| Mechanical, measured part / `cad` | [compiling-cad](skills/compiling-cad/SKILL.md) | `u1 compile` | core + OpenSCAD or `cad` (build123d) |
| Existing STL, OBJ, 3MF / `mesh` | [editing-mesh](skills/editing-mesh/SKILL.md) | `u1 mesh` | core, `mesh-edit` for voxel |
| 1 or 3–4 views / `photo` | [image-to-3d](skills/image-to-3d/SKILL.md) | `u1 photo` | `ai3d-local` (add `--multiview` for several views) or opt-in `ai3d-cloud` |
| Sculpture from words / `organic` | [creating-organic](skills/creating-organic/SKILL.md) | `u1 concept` → approved image → `u1 photo --concept` | agent image tool + photo pack |

All routes converge on `preview → dfam → visual approval → handoff`. Levels 1–2 add `slice → check-gcode → printer`. [Compare approved slices](skills/slicing-orca/SKILL.md) for time and material only after checking detail and support. GPU inference, paid service and physical print validation remain open.

## Core guidance & knowledge

| File | When to read it |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Every session: onboarding flow, user-friendly rules, 3 autonomy levels, safety boundaries |
| [agent.md](agent.md) | Before generating CAD, slicing, or printer commands: dialogue rules, DfAM defaults, safety, levels 0/1/2 |
| [README.md](README.md) | Public overview (EN + IT), supported printers/slicers, quick start, and field status |
| [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) | Environment requirements, tiers, and manual replication details |
| [docs/SCEGLI_PYTHON.md](docs/SCEGLI_PYTHON.md) | Plain-language VS Code Python interpreter guide (Italian) |

## Hardware profiles & printer knowledge (`printers/`)

| File | Scope |
| --- | --- |
| [printers/snapmaker_u1.json](printers/snapmaker_u1.json) · [printers/snapmaker_u1.md](printers/snapmaker_u1.md) | Native Snapmaker U1 profile (270³ bed, 4 independent toolheads `T0–T3`, `moonraker-u1`) |
| [printers/klipper_generic.json](printers/klipper_generic.json) · [printers/klipper_generic.md](printers/klipper_generic.md) | Dynamic Klipper / Moonraker discovery (Voron, Creality K1/K2/Ender-3 V3, Elegoo, QIDI, Sovol) |
| [printers/fdm_generic.json](printers/fdm_generic.json) · [printers/fdm_generic.md](printers/fdm_generic.md) | Any Slicer-First FDM printer (Bambu Lab, Prusa, Marlin, Snapmaker Artisan/J1/A-series, Anycubic) |
| [printers/bambu_p1_x1.json](printers/bambu_p1_x1.json) · [printers/prusa_mk4.json](printers/prusa_mk4.json) · [printers/ender3_v3.json](printers/ender3_v3.json) · [printers/voron_24_300.json](printers/voron_24_300.json) | Ready-to-use brand presets for `u1 init --preset` |
| [Manual_Asset/Snapmaker_U1_Quick_Start_Guide_V1.2.0.md](Manual_Asset/Snapmaker_U1_Quick_Start_Guide_V1.2.0.md) | Official Snapmaker U1 Quick Start reference |

## Workflows (`skills/`)

| Skill | Purpose |
| --- | --- |
| [skills/configuring-printer/SKILL.md](skills/configuring-printer/SKILL.md) | First-session discovery (`u1 discover`) and printer setup (Quick or Guided mode) |
| [skills/u1-pipeline/SKILL.md](skills/u1-pipeline/SKILL.md) | Interview → choose an entry above → preview → DfAM → 3MF handoff |
| [skills/checking-environment/SKILL.md](skills/checking-environment/SKILL.md) | Environment checks (`u1 doctor`) and 1-command bootstrap |
| [skills/compiling-cad/SKILL.md](skills/compiling-cad/SKILL.md) | OpenSCAD / build123d compile loop with self-healing on stderr |
| [skills/inspecting-geometry/SKILL.md](skills/inspecting-geometry/SKILL.md) | Multi-angle PNG visual inspection |
| [skills/validating-dfam/SKILL.md](skills/validating-dfam/SKILL.md) | Deterministic wall, overhang, watertight, and bed-fit checks |
| [skills/assembling-3mf/SKILL.md](skills/assembling-3mf/SKILL.md) | Compliant multi-part / multi-color 3MF assembly (`#RRGGBB` + `model_settings.config`) |
| [skills/slicing-orca/SKILL.md](skills/slicing-orca/SKILL.md) | Opt-in CLI slicing with auto-flattened profiles and G-code verification (Level 1+) |
| [skills/controlling-u1/SKILL.md](skills/controlling-u1/SKILL.md) | Opt-in LAN upload (`print=false`), deterministic `preflight`, and gated print start (Level 2) |

## Code, scripts & verification

- **Bootstrap (zero system Python required):** [scripts/bootstrap.ps1](scripts/bootstrap.ps1) (Windows), [scripts/bootstrap.sh](scripts/bootstrap.sh) (macOS/Linux), [scripts/bootstrap.py](scripts/bootstrap.py)
- **CLI launcher (auto-uses `.venv`):** [scripts/u1](scripts/u1) → [src/u1tools/cli.py](src/u1tools/cli.py)
- **Backends:** [src/u1tools/backends/](src/u1tools/backends/base.py) (`none_backend`, `moonraker`, `moonraker_u1`)
- [Router](src/u1tools/routing.py) · [pack installer](src/u1tools/packs.py) · [doctor](src/u1tools/doctor.py) · [mesh](src/u1tools/mesh.py) · [photo orchestration](src/u1tools/photo.py) · [TRELLIS.2](src/u1tools/trellis.py) · [fal worker](src/u1tools/ai3d_cloud.py) · [slice comparison](src/u1tools/compare_slices.py)
- **Tests** in [tests/](tests/test_cli_e2e.py) include [offline routing](tests/test_routing.py), [geometry](tests/test_mesh.py), [quality](tests/test_art_quality.py), [mock cloud](tests/test_ai3d_cloud.py) and [slice comparisons](tests/test_compare_slices.py).
