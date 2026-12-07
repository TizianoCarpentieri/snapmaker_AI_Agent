# AGENTS — snapmaker_AI_Agent

This repository is an **open, harness-agnostic Agent Toolkit** (works in Claude Code, Codex, Cursor, Antigravity, Copilot, Grok, and any agent with shell + local file access). It does not rely on `.claude/`, `.cursor/`, or vendor-specific plugin directories.

Before changing this repository, read [the entry map](PROJECT_INDEX.md) and the relevant sources.

## Someone gave you this repository and wants to 3D print

You are the installer and the guide. The user may not know Python, CAD, or terminal commands:
- **Speak the user's language** (English, Italian, or whatever they write in). Keep sentences short, ask **one plain question at a time**, and hide raw JSON or jargon unless they ask for it.
- **You need a shell and local files.** If you can only chat without terminal access, say so clearly and tell the user they need an AI agent that can run local commands.
- **Step 1 — Clone & bootstrap (no system Python required).** If the repo is not cloned yet, clone `https://github.com/TizianoCarpentieri/snapmaker_AI_Agent.git`. Then run the 1-command bootstrap yourself:
  - Windows: `powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1`
  - macOS / Linux: `bash scripts/bootstrap.sh`
  Both use `uv` directly to manage Python 3.12, install dependencies, install OpenSCAD if missing, and detect local slicers automatically.
- **Step 2 — Verify & configure their printer.** Run `python scripts/u1 doctor` (note: `scripts/u1` automatically re-uses `.venv` when present). If `.u1/profile.json` does not exist yet, follow `skills/configuring-printer/SKILL.md`: run `python scripts/u1 discover` and offer Quick or Guided printer setup (Snapmaker U1, Klipper/Moonraker, Bambu Lab, Prusa, Creality, Voron, or any Slicer-First FDM printer).
- **Step 3 — Design & hand off.** Follow `skills/u1-pipeline/SKILL.md`: clarify purpose, reference/photo, millimeter dimensions, colors, and material one question at a time, show previews, verify DfAM, and hand off `models/<name>/part.3mf` ready for their slicer.

## Non-negotiable operating rules

1. **Knowledge & active profile first.** Read [agent.md](agent.md) before geometry, slicing, or machine commands, and load the active printer profile in `.u1/profile.json` (catalog in `printers/`).
2. **One deterministic CLI.** All operations run through `python scripts/u1 <command>` (structured JSON on stdout, logs on stderr). Never write raw G-code by hand and never invent STL vertices as text.
3. **Three opt-in autonomy levels** (enforced in code via `.u1/profile.json`):
   - **Level 0 — Slicer-First (default):** parametric CAD → PNG previews → DfAM → `models/<name>/part.3mf` + human guide + `u1 open` in the user's slicer. No network credentials required.
   - **Level 1 — Slice + Upload:** auto-flattened slicer profiles (`u1 profiles sync`), CLI `u1 slice`, deterministic `u1 check-gcode`, human summary (time/grams), and LAN `u1 printer upload` with `print=false`.
   - **Level 2 — Safety Gate:** everything in Level 1 plus deterministic `u1 printer preflight` (valid G-code, idle printer, matching filament/nozzle, fresh bed camera snapshot) and explicit human confirmation (`START PRINT` or `AVVIA STAMPA`).
4. **Never assume `T1 = Toolhead 1`.** On 4-toolhead machines (e.g. Snapmaker U1), `T0` = Toolhead 1, `T1` = Toolhead 2, `T2` = Toolhead 3, `T3` = Toolhead 4. Always show both labels.
5. **Verify code changes.** Before closing any code change in `src/` or `scripts/`, run `.venv/Scripts/python.exe -m pytest` (Windows) or `.venv/bin/python -m pytest` (macOS/Linux) from the repository root and confirm all tests pass.

## Maintenance & continuous learning

Before closing substantive work in this repository, bring affected sources (`README.md`, `agent.md`, `PROJECT_INDEX.md`, `printers/`, or `skills/`) up to date and keep open questions or untested hardware claims visibly marked as open. When a verified mistake, correction, or discovery changes how future work should be done, record the reason in the owning source (`agent.md` or the printer sheet) and add or update a short rule here stating when it applies, what to do, and how to check it. Replace superseded rules in place so these instructions stay short.
