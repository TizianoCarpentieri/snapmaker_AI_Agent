# AGENTS — snapmaker_AI_Agent

This is the **single root instruction file** for `snapmaker_AI_Agent` — an open, harness-agnostic **Agent Toolkit** (works in Claude Code, Codex, Cursor, Antigravity, Copilot, Grok, and any agent with shell + local file access). No `.claude/`, `.cursor/`, or vendor-specific plugin folders are used.

Before changing this repository or running workflows, read [PROJECT_INDEX.md](PROJECT_INDEX.md) and open only the source needed for the task. Extended technical rules (DfAM defaults, autonomy levels 0/1/2, safety limits, sculpture notes) live in [docs/KNOWLEDGE.md](docs/KNOWLEDGE.md).

## Someone gave you this repository and wants to 3D print

You are the installer, environment checker, and guide. The user may not know Python, CAD, or terminal commands:
- **Speak the user's language** (English, Italian, or whatever they write in). Keep sentences short, ask **one plain question at a time**, and hide raw JSON or jargon unless they ask for it.
- **You need a shell and local files.** If you can only chat without terminal access, say so clearly and tell the user they need an AI agent that can run local commands.

## Agentic readiness loop (check → inform → confirm → install → work)

Follow this order on every new PC or new request:

1. **Check core readiness first.**
   - If the repo is not cloned yet, clone `https://github.com/TizianoCarpentieri/snapmaker_AI_Agent.git`.
   - If `.venv` does not exist yet, ask the user for approval before running bootstrap:
     - Lightweight core setup (Python 3.12 + CPU mesh/DfAM/handoff + slicer detection, **no** OpenSCAD or slicer download yet):
       - Windows: `powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1 --skip-apps`
       - macOS / Linux: `bash scripts/bootstrap.sh --skip-apps`
     - Full default setup (includes OpenSCAD for parametric `.scad` CAD): omit `--skip-apps`.
   - Run `python scripts/u1 doctor` (`scripts/u1` automatically uses `.venv` when present).
   - If `.u1/profile.json` does not exist yet, follow [skills/configuring-printer/SKILL.md](skills/configuring-printer/SKILL.md) (`python scripts/u1 discover` → Quick or Guided `u1 init`).

2. **Match the user's goal to a route.** Clarify what they want (one question at a time), then run `python scripts/u1 route CASE` (add `--views 3|4`, `--engine fal-meshy`, and `--need-slice` when time/gram estimates or Level 1/2 slicing are needed):

| CASE | Skill | CLI | Dependencies / Pack |
| --- | --- | --- | --- |
| `cad` precise measured part | [compiling-cad](skills/compiling-cad/SKILL.md) | `u1 compile` | core + OpenSCAD (`~30 MB`) or `cad` (`build123d`) |
| `mesh` edit STL / OBJ / 3MF / GLB | [editing-mesh](skills/editing-mesh/SKILL.md) | `u1 mesh` | core; `mesh-edit` only for voxel remesh |
| `photo` 1 or 3–4 views | [image-to-3d](skills/image-to-3d/SKILL.md) | `u1 photo` | `ai3d-local` (`~11.1 GB`, NVIDIA GPU) or opt-in `ai3d-cloud` |
| `photo` / `organic` via Rodin MCP | [rodin-mcp](skills/rodin-mcp/SKILL.md) | `u1 route photo\|organic --engine rodin-mcp` | Hyper3D Rodin MCP (`https://api.hyper3d.com/api/mcp`, OAuth) or `@hyper3d/cli` |
| `organic` sculpture from words | [creating-organic](skills/creating-organic/SKILL.md) | `u1 concept` → approved 2D → `u1 photo --concept` or Rodin MCP | image tool + photo pack / Rodin MCP |

3. **Gate every missing dependency behind user confirmation.**
   - If `u1 route` returns `ready: true` and no blocking `missing_actions` → **start working immediately**.
   - If `missing_actions` is non-empty → **never silently download apps, slicers, or multi-GB AI models, and never trigger paid cloud calls without approval.**
     1. Run any safe `dry_run_command` listed in `missing_actions` first (e.g. `python scripts/u1 setup-pack ai3d-local --dry-run`) to verify hardware/blockers without writing anything.
     2. Explain clearly in the user's language **what is missing**, **why it is needed for their request**, and the **approximate download size / prerequisites** (OpenSCAD, Snapmaker Orca / OrcaSlicer, `build123d`, `mesh-edit`, TRELLIS.2 weights, or `u1 profiles sync`).
     3. Wait for an explicit **OK**, install **only** what is required for the requested task, re-run `u1 doctor` / `u1 route`, and proceed.

4. **Assess capabilities, plan with consent, verify visually, and propose 3 slicer variants.**
   - Read `capabilities` from `u1 doctor` to check what this PC can really do: **local AI 3D** (GPU/VRAM), **CAD** (`OpenSCAD`/`build123d`) for precision geometry or modifications, **image/mesh verification & repair** (`u1 preview`, `u1 dfam`, `u1 mesh`, `u1 eval`, `u1 mv-check`), **Hyper3D Rodin MCP / CLI**, and **installed slicers**.
   - For organic/figurative sculptures — or PCs without a strong NVIDIA GPU — honestly propose **[Hyper3D Rodin MCP](skills/rodin-mcp/SKILL.md)**: if unconfigured, guide the user to add `https://api.hyper3d.com/api/mcp` (or `@hyper3d/cli`); if configured, guide OAuth sign-in if needed; **always present a clear, tailored action plan and wait for explicit consent before generating or spending credits**.
   - Follow [skills/u1-pipeline/SKILL.md](skills/u1-pipeline/SKILL.md): converge on `preview → dfam → visual approval → handoff` (`models/<name>/part.3mf` + slicer guide).
   - Once the `.3mf` is approved, confirm **which slicer** the user will use, consult its **official documentation** (never guess setting names), and present **3 concrete print variants** (Maximum Safety & Detail · Balanced · Fast & Material-Saving) comparing **time, reliability/safety, and filament grams** — running real `u1 slice --set ...` + `u1 check-gcode` + `u1 compare-slices` whenever a CLI slicer is available.
   - When the user asks to **publish or package a model for 3D-printing marketplaces** (MakerWorld, Printables, Cults3D, Etsy), follow [skills/publishing-marketplace/SKILL.md](skills/publishing-marketplace/SKILL.md) and run `python scripts/u1 publish-pack` to collect verified STL/3MF/Etsy (`<= 20 MB`, `<= 5` files, `<= 70` chars), `PRINT_GUIDE.txt`, DfAM/slicer/G-code metrics, renders, and `publish_manifest.json` (`1.0`).

## Geometry & AI 3D guardrails

- **Docs-first, Math-first & Multi-stage quality:** When designing, choosing, or optimizing 3D/AI/CAD/slicer pipelines, check official upstream documentation, recent releases, and license territory (e.g. Hunyuan3D 2.0/2.1 excludes the EU) instead of relying solely on training-set assumptions. Use mathematics, geometry, and composite multi-stage pipelines (parametric CAD, Blender `bpy`, signal/normal processing, frequency separation, hybrid decomposition) rather than accepting mediocre one-shot AI outputs; verify every candidate across all 7 rendered angles (`bottom.png` included) plus `u1 dfam`.
- For several views require `tiers.ai3d_local_multiview` or the approved cloud path. Never silently drop views or send paid requests. Get explicit permission for each photo upload and cost.
- For shape-only local `trellis-cli` (`--no-texture`), never pass raw FlexiDualGrid output directly to Python `trimesh`; use C++ narrow-band DC remesh (`--dump-post`) with `--band 1`, resolve DC pinch edges for float32 STL round-trips, and avoid coarse greedy simplification that facets smooth surfaces (use GPU/C++ QEM via `post-replay` OBJ mode `--target-faces` when reducing polycount). Verify triangle edge lengths, `bed_contact_area_mm2`, and `watertight: true` on the exported STL.
- Semantic-conditioning models (such as standard TRELLIS.2 / DINOv3) can drift on figurative likeness and fine anatomy even in multi-view, and open-source multi-view models blur profiles when input views deviate from strict `90°` intervals (e.g. `~75°`); prefer calibrated orthogonal views, VLM framing normalization on handheld photo sets, native camera-aware `--engine pixal3d-mv` / `u1 mv-reconstruct` (padded square without 4/3 stretch, `u1 mv-check` regional conflict masking including hands/limbs where artists shift heights across views, `--turnaround-ortho` on turnaround sheets, `--estimate-cameras --azimuths` hybrid mode on static-background turntables where MapAnything extrinsics collapse), and for high-frequency facial likeness add composite P2 refinement (`--refine direct3d`, `18–22` steps, moderate `cfg 2.8–3.5`, skin-masked FFT anti-layer-line de-striping on photos of 3D-printed busts, `--d3d-max-tokens < 65535` CUDA limit) followed by `fuse-p2` (drop Direct3D Marching Cubes negative internal shells first, protect front-visible surfaces via z-buffer, blend only occluded rear geometry back onto the MV base, QEM directly from `1536³` without `1024` downsampling, and resolve float32 STL pinch edges at target mm scale). Never run sparse `RBF` face warping or multi-pass blind normal inflation on sculpted high-poly faces, and never run `Direct3D-V3` *without* `--coarse-mesh` on truncated ROI head crops (it collapses to a flat 2D plate; use `Pixal3D 1536` ROI or pass a cropped `P1` coarse mesh). Always inspect `1:1` face close-ups AND all 7 angles (including `bottom.png`) side-by-side with the user, never self-grade likeness high on smoothness, 2D landmark metrics, or global silhouette alone, and keep verified facts visibly separated from unverified hypotheses.
- Preserve fine detached features with `--keep-parts` and check each body in `u1 dfam toolmap.json`. A curved pole is not a flat base. Check `bed_contact_area_mm2` and inspect closure layer by layer before recommending hollow interiors. Only compare time and grams among visually approved slices.
- If CAD exports a sphere with degenerate pole triangles, run `u1 mesh repair` on a copy. Repeat `preview` and `dfam` and verify the cavity and wall before handoff.
- When auditing or sharing `.3mf` projects for Snapmaker U1, inspect `paint_seam` attributes inside `3D/Objects/*.model` (not only `seam_position`), export natively with matching **Snapmaker Orca 2.4.2** (`stainless_steel` on stock 0.4 mm nozzles, official `@Snapmaker U1` process/filament IDs, no `compatible_prints` key in `project_settings.config`; note Windows CLI auto-retries without `--export-3mf` in `slice.py` when Orca 2.4.2 hits `0xC0000005`), check tree supports against floating islands (`tree_support_wall_count = 1`, `25°`, `support_critical_regions_only = 0`, `organic` or `tree_slim`), and confirm full-height `extrusion_bbox` via `u1 check-gcode`.

## Non-negotiable operating rules

1. **Knowledge & active profile first.** Read [docs/KNOWLEDGE.md](docs/KNOWLEDGE.md) before geometry, slicing, or machine commands, and load the active printer profile in `.u1/profile.json` (catalog in `printers/`).
2. **One deterministic CLI.** All operations run through `python scripts/u1 <command>` (structured JSON on stdout, logs on stderr). Never write raw G-code by hand and never invent STL vertices as text.
3. **Three opt-in autonomy levels** (enforced in code via `.u1/profile.json`):
   - **Level 0 — Slicer-First (default):** geometry → PNG previews → DfAM → human review → `models/<name>/part.3mf` + guide + `u1 open`. No printer credentials required.
   - **Level 1 — Slice + Upload:** auto-flattened slicer profiles (`u1 profiles sync`), CLI `u1 slice`, deterministic `u1 check-gcode`, human summary (time/grams), and LAN `u1 printer upload` with `print=false`.
   - **Level 2 — Safety Gate:** everything in Level 1 plus deterministic `u1 printer preflight` (valid G-code, idle printer, matching filament/nozzle, fresh bed camera snapshot) and explicit human confirmation (`START PRINT` or `AVVIA STAMPA`).
4. **Never assume `T1 = Toolhead 1`.** On 4-toolhead machines (e.g. Snapmaker U1), `T0` = Toolhead 1, `T1` = Toolhead 2, `T2` = Toolhead 3, `T3` = Toolhead 4. Always show both labels.
5. **Verify code changes.** Before closing any code change in `src/` or `scripts/`, run `.venv/Scripts/python.exe -m pytest` (Windows) or `.venv/bin/python -m pytest` (macOS/Linux) from the repository root and confirm all tests pass.

## Maintenance & continuous learning

Before closing substantive work in this repository, bring affected sources (`README.md`, `AGENTS.md`, `docs/KNOWLEDGE.md`, `PROJECT_INDEX.md`, `printers/`, or `skills/`) up to date and keep open questions or untested hardware claims visibly marked as open. When a verified mistake, correction, or discovery changes how future work should be done, record the reason in the owning source ([docs/KNOWLEDGE.md](docs/KNOWLEDGE.md) or the printer sheet) and add or update a short rule here stating when it applies, what to do, and how to check it. Replace superseded rules in place so these instructions stay short.
