---
name: checking-environment
description: Use when cloning this repo, before the first CAD compile, when OpenSCAD/Orca/Python fail to start, or when the user asks to bootstrap/doctor/replicate the environment. Slash: /checking-environment
---

# Checking environment

Un LLM non deve indovinare i binari. Lo stato dell’ambiente è un JSON, non una chiacchiera.

## Obbligo

Prima di `compile` / `preview` / `dfam` in una sessione nuova (o dopo un errore “command not found”):

```bash
python scripts/u1 doctor
```

- `ok: true` e `tiers.core_llm_cad_loop: true` → procedi.
- `errors` non vuoto → **non** generare geometria. Mostra gli errori e indica `bash scripts/bootstrap.sh`.
- `warnings` (Orca assente, stampante non configurata) → il loop CAD resta valido; slicing e Moonraker restano opt-in.

## Replica da clone

```bash
# macOS / Linux
python3 scripts/bootstrap.py
# oppure: bash scripts/bootstrap.sh

# Windows (PowerShell)
powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1
```

Poi attiva il venv (`source .venv/bin/activate` / `.venv\Scripts\activate`).

Python di progetto: **3.12** (`.python-version`). Il Python di sistema può essere più nuovo: `build123d`/OCCT vogliono 3.11–3.12. OpenSCAD è il CAD **garantito**. Snapmaker Orca serve per aprire il `.3mf` e stampare; il bootstrap lo scarica se manca (`--skip-orca` per ometterlo).

Dettagli e livelli (core / slicing / printer): `docs/REQUIREMENTS.md`. Vincoli macchina: `agent.md`.
