# Entry Map — snapmaker_AI_Agent

Quick map of `snapmaker_AI_Agent` (v0.2.0), an open, harness-agnostic **Agent Toolkit** for 3D printing. Read [AGENTS.md](AGENTS.md) first (the single root agent file), then open only the source needed for the current task.

## Start here — Decision loop (ready vs. missing)

Every session starts from the same deterministic check:

1. **Check the PC:** run `python scripts/u1 doctor` (if `.venv` does not exist yet, ask the user before running `scripts/bootstrap.ps1 --skip-apps` on Windows or `scripts/bootstrap.sh --skip-apps` on macOS/Linux).
2. **Route the request:** run `python scripts/u1 route CASE [--views 1|3|4] [--engine trellis2|fal-meshy] [--need-slice]` (add `--need-slice` whenever the user wants print time/gram estimates, slice comparisons, or Level 1/2 slicing).
3. **Act on `ready` and `missing_actions`:**
   - **`ready: true` and no blocking `missing_actions`** → **start working immediately** with the skill in the table below.
   - **Anything missing (`missing_actions` non-empty)** → run any `dry_run_command` first to check hardware/blockers, **inform the user** in plain words (what is missing, approximate download size, prerequisites), and **wait for explicit OK** before installing OpenSCAD, Snapmaker Orca / OrcaSlicer, `cad`, `mesh-edit`, `ai3d-local`, `ai3d-cloud`, or syncing profiles (`u1 profiles sync`).
4. **Never download unused tools:** e.g. a `photo` or `mesh` request does not need OpenSCAD; Level 0 `.3mf` handoff does not force a 200 MB slicer download.

See [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) for full hardware tiers and the RTX 3090 field checklist.

## Choose a workflow

| Intent / CASE | Skill | Entry command | Dependencies (installed only on approval) |
| --- | --- | --- | --- |
| Mechanical, measured part / `cad` | [compiling-cad](skills/compiling-cad/SKILL.md) | `u1 compile` | core + OpenSCAD (`~30 MB`) or `cad` (`build123d`) |
| Existing STL, OBJ, 3MF, GLB / `mesh` | [editing-mesh](skills/editing-mesh/SKILL.md) | `u1 mesh` | core; `mesh-edit` only for voxel remesh |
| 1 or 3–4 views / `photo` | [image-to-3d](skills/image-to-3d/SKILL.md) | `u1 photo` | `ai3d-local` (`~11.1 GB`, add `--multiview` for 3–4 views) or opt-in `ai3d-cloud` |
| Organic / photo via Hyper3D Rodin MCP | [rodin-mcp](skills/rodin-mcp/SKILL.md) | `u1 route photo\|organic --engine rodin-mcp` | Hyper3D Rodin MCP (`https://api.hyper3d.com/api/mcp`, OAuth) or `@hyper3d/cli` |
| Sculpture from words / `organic` | [creating-organic](skills/creating-organic/SKILL.md) | `u1 concept` → approved image → `u1 photo --concept` or Rodin MCP | agent image tool + photo pack / Rodin MCP |
| Print estimates & 3 slicer variants (`--need-slice`) | [slicing-orca](skills/slicing-orca/SKILL.md) | `u1 profiles sync` → `u1 slice --set` / `u1 compare-slices` | CLI slicer (`snapmaker-orca` / `orcaslicer`, `~200 MB`) + flattened JSON profiles |
| Marketplace publish pack (`publish`) | [publishing-marketplace](skills/publishing-marketplace/SKILL.md) | `u1 publish-pack` | core (`--etsy-auto-qem` uses `ai3d-local` `post-replay` if present) |

All routes converge on `preview → dfam → visual approval → handoff`, followed by slicer-aware 3-variant print optimization (`skills/slicing-orca/SKILL.md`). Levels 1–2 add `slice --set → check-gcode → compare-slices → printer`. RTX 3090 Windows setup, multiview build (`6b9d57fb`), TRELLIS.2 single/multi-view (`512`/`1024`/`1536`), Pixal3D (`1024`/`1536`, `--fov`), native **Pixal3D MV** (`1024`/`1536`, `u1 mv-reconstruct` / `--engine pixal3d-mv`, `MapAnything Apache`), composite **P1 → P2** refinement (`--refine direct3d` + GPU `fuse-p2`), **Hyper3D Rodin MCP** detection & guided setup (`skills/rodin-mcp/SKILL.md`), lossless hollow solidification (`u1 mesh solidify`), `post-replay` OBJ QEM decimation, and real Snapmaker Orca 2.4.2 CLI/GUI slicing (including auto-retry without crashing `--export-3mf` and `--set` process overrides) + `u1 check-gcode` + `u1 compare-slices` are field-tested (see [docs/KNOWLEDGE.md](docs/KNOWLEDGE.md) and [printers/snapmaker_u1.md](printers/snapmaker_u1.md)); physical print validation across additional non-U1 hardware remains open.

## Core guidance & knowledge

| File | When to read it |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Every session (single root agent file): readiness & consent loop, onboarding, autonomy levels, safety boundaries |
| [docs/KNOWLEDGE.md](docs/KNOWLEDGE.md) | Before generating CAD, slicing, or printer commands: dialogue rules, DfAM defaults, sculpture quality notes, safety, levels 0/1/2 |
| [README.md](README.md) | Public overview (EN + IT), supported printers/slicers, quick start, and field status |
| [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) | Environment requirements, tiers, on-demand packs, and RTX 3090 replication details |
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
| [skills/u1-pipeline/SKILL.md](skills/u1-pipeline/SKILL.md) | Interview → check readiness & route → preview → DfAM → 3MF handoff |
| [skills/checking-environment/SKILL.md](skills/checking-environment/SKILL.md) | Environment checks (`u1 doctor`), missing-dependency gate, and 1-command bootstrap |
| [skills/compiling-cad/SKILL.md](skills/compiling-cad/SKILL.md) | OpenSCAD / build123d compile loop with self-healing on stderr |
| [skills/inspecting-geometry/SKILL.md](skills/inspecting-geometry/SKILL.md) | Multi-angle PNG visual inspection |
| [skills/validating-dfam/SKILL.md](skills/validating-dfam/SKILL.md) | Deterministic wall, overhang, watertight, and bed-fit checks |
| [skills/assembling-3mf/SKILL.md](skills/assembling-3mf/SKILL.md) | Compliant multi-part / multi-color 3MF assembly (`#RRGGBB` + `model_settings.config`) |
| [skills/publishing-marketplace/SKILL.md](skills/publishing-marketplace/SKILL.md) | Standardized marketplace publish pack (`publish_manifest.json`, STL/3MF/Etsy `<=20 MB`, `PRINT_GUIDE.txt`, renders, portal checks) |
| [skills/rodin-mcp/SKILL.md](skills/rodin-mcp/SKILL.md) | Opt-in Hyper3D Rodin MCP guided setup, OAuth auth, explicit plan consent, and `u1` verification loop |
| [skills/slicing-orca/SKILL.md](skills/slicing-orca/SKILL.md) | Slicer-aware docs-first optimization (3 variants: safe/balanced/fast), `u1 slice --set`, and G-code verification |
| [skills/controlling-u1/SKILL.md](skills/controlling-u1/SKILL.md) | Opt-in LAN upload (`print=false`), deterministic `preflight`, and gated print start (Level 2) |

## Code, scripts & verification

- **Bootstrap (zero system Python required):** [scripts/bootstrap.ps1](scripts/bootstrap.ps1) (Windows), [scripts/bootstrap.sh](scripts/bootstrap.sh) (macOS/Linux), [scripts/bootstrap.py](scripts/bootstrap.py) (`--skip-apps`, `--skip-openscad`, `--install-slicer`)
- **CLI launcher (auto-uses `.venv`):** [scripts/u1](scripts/u1) → [src/u1tools/cli.py](src/u1tools/cli.py)
- **Backends:** [src/u1tools/backends/](src/u1tools/backends/base.py) (`none_backend`, `moonraker`, `moonraker_u1`)
- [Router](src/u1tools/routing.py) · [pack installer](src/u1tools/packs.py) · [doctor](src/u1tools/doctor.py) · [mesh](src/u1tools/mesh.py) · [photo orchestration](src/u1tools/photo.py) · [TRELLIS.2](src/u1tools/trellis.py) · [fal worker](src/u1tools/ai3d_cloud.py) · [slice comparison](src/u1tools/compare_slices.py) · [marketplace publish pack (`u1 publish-pack`)](src/u1tools/publish_pack.py) · [P0 evaluator (`u1 eval`)](src/u1tools/eval3d.py) · [P1 cameras](src/u1tools/cameras.py) · [P1 MV consistency (`u1 mv-check`)](src/u1tools/mv_consistency.py) · [P1 Pixal3D MV (`u1 mv-reconstruct`)](src/u1tools/pixal3d_mv.py) · [P1 GPU worker](src/u1tools/pixal3d_mv_worker.py)
- **Tests** in [tests/](tests/test_cli_e2e.py) include [offline routing](tests/test_routing.py), [geometry](tests/test_mesh.py), [quality](tests/test_art_quality.py), [P0 benchmark evaluator](tests/test_eval3d.py), [P1 cameras & consistency](tests/test_cameras_and_consistency.py), [P1 Pixal3D MV](tests/test_pixal3d_mv.py), [mock cloud](tests/test_ai3d_cloud.py), [slice comparisons](tests/test_compare_slices.py) and [marketplace publish pack](tests/test_publish_pack.py).
