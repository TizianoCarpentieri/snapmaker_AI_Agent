# Agent Stampante U1

Toolchain per produrre modelli 3D **stampabili** sulla [Snapmaker U1](https://wiki.snapmaker.com/en/snapmaker_u1). Qualsiasi LLM in un IDE (Grok, Claude Code, Cursor, Copilot, …) usa gli stessi vincoli e gli stessi comandi.

Flusso di default (niente API stampante):

**chiedi cosa serve → genera il pezzo → mostra l’anteprima → consegna un `.3mf` da aprire in Snapmaker Orca.**

## Clone su un PC nuovo (macOS o Windows)

Serve: un IDE con un LLM, e rete. Non serve essere maker.

**macOS / Linux**

```bash
git clone https://github.com/TizianoCarpentieri/snapmaker_u1-AI_Agent.git AgentStampanteU1
cd AgentStampanteU1
python3 scripts/bootstrap.py
source .venv/bin/activate
python scripts/u1 doctor
```

**Windows (PowerShell)**

```powershell
git clone https://github.com/TizianoCarpentieri/snapmaker_u1-AI_Agent.git AgentStampanteU1
cd AgentStampanteU1
powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1
.\.venv\Scripts\activate
python scripts\u1 doctor
```

Il bootstrap:

1. installa `uv` e Python **3.12** nel `.venv` (anche se sul PC c’è un Python più nuovo);
2. installa i pacchetti Python del progetto;
3. se mancano, scarica **OpenSCAD** e **Snapmaker Orca** in una cartella utente (niente password admin);
4. prova a installare le estensioni VS Code raccomandate;
5. lancia `u1 doctor` e un cubo di prova.

Flag utili: `--skip-apps` (solo Python), `--skip-orca` (OpenSCAD sì, Orca no — Orca pesa ~200 MB).

`python scripts/u1 doctor` è ok quando `ok: true` e `tiers.core_llm_cad_loop: true`. Orca assente è un warning: puoi comunque generare il 3MF e aprirlo dopo.

### Un click in VS Code (anche se non sai cos’è Python)

Apri **questa cartella** in VS Code. Poi:

1. Mac: **Cmd+Shift+P** — Windows: **Ctrl+Shift+P**
2. Scrivi `interprete` → **Python: Select Interpreter**
3. Scegli la riga con **`.venv`** e **`3.12`**. Non quella con `3.14`.

È come scegliere la cassetta degli attrezzi del progetto, non quella del computer. Guida con le schermate a parole: [`docs/SCEGLI_PYTHON.md`](docs/SCEGLI_PYTHON.md).

Dettaglio tecnico: [`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md).

## Cosa deve leggere un LLM

| File | Ruolo |
| --- | --- |
| [`AGENTS.md`](AGENTS.md) | Puntatore universale |
| [`agent.md`](agent.md) | Vincoli U1 **e** come parlare all’utente (sezione 11) |
| [`skills/u1-pipeline/SKILL.md`](skills/u1-pipeline/SKILL.md) | Dal “fammi un supporto” al file per Orca |
| [`Manual_Asset/Snapmaker_U1_Quick_Start_Guide_V1.2.0.md`](Manual_Asset/Snapmaker_U1_Quick_Start_Guide_V1.2.0.md) | Quick Start ufficiale |

## CLI

```text
python scripts/u1 doctor
python scripts/u1 compile examples/cube.scad -o artifacts/cube.stl
python scripts/u1 preview artifacts/cube.stl -d artifacts/preview
python scripts/u1 dfam artifacts/cube.stl
python scripts/u1 handoff artifacts/cube.stl -d models/cube --tool T0 --material PLA
python scripts/u1 open models/cube/part.3mf    # apre Snapmaker Orca, stesso PC
```

JSON su stdout, log su stderr.

Il file da stampare è **`models/<nome>/part.3mf`**. Istruzioni umane in `APRI_IN_ORCA.md`.

## Layout

```
agent.md                 conoscenza U1 + interview
AGENTS.md                contratto per qualsiasi agente
skills/                  skill universali
scripts/bootstrap.py     installa venv + app (Mac/Windows)
scripts/u1               CLI
src/u1tools/             implementazione
docs/REQUIREMENTS.md     come replicare l’ambiente
Manual_Asset/            Quick Start
models/                  output dei pezzi (non in git)
```
