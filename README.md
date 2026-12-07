# Agent Stampante 3D — Toolchain AI Universale (Snapmaker U1, Klipper/Moonraker, FDM)

Toolchain **harness-agnostica** per trasformare un'idea in linguaggio naturale in un **modello 3D verificato e stampabile in sicurezza** con qualsiasi LLM (Claude Code, Cursor, Antigravity, Copilot, Codex, Grok, …).

## Stampanti supportate

1. **Snapmaker U1** (supporto nativo completo: 4 toolhead indipendenti `T0`–`T3`, `moonraker-u1`, `print_task_config`, `filament_detect`, Snapmaker Orca).
2. **Qualsiasi stampante Klipper / Moonraker** (Voron, Creality K1/K2/Ender-3 V3, Elegoo Neptune 4, QIDI, Sovol, …) con **discovery dinamico** degli oggetti Klipper (`moonraker-generic`).
3. **Qualsiasi stampante FDM in modalità Slicer-First** (Bambu Lab, Prusa, Marlin, Snapmaker Artisan/J1/A-series, …) con `.3mf` conforme 3MF Core (colori `#RRGGBB` + `Metadata/model_settings.config`) e controlli DfAM su misura.

## 3 Livelli di Autonomia (opt-in)

| Livello | Flusso | Cosa fa |
| --- | --- | --- |
| **Livello 0** *(default rapido)* | **Slicer-First** | CAD parametrico → preview PNG → `dfam` → `part.3mf` (anche multicolore) + card guidata + apertura nello slicer (`u1 open`) |
| **Livello 1** *(semi-auto)* | **Slice + Upload** | Slicing CLI con profili auto-flattened + validazione G-code + riepilogo umano (tempo/grammi) + upload in rete (`print=false`) |
| **Livello 2** *(stampa guidata)* | **Safety Gate** | Tutto il Livello 1 + `preflight` deterministico nel codice (G-code valido, stampante `standby`, filamento/ugello, foto camera fresca) + conferma esplicita su piatto libero (`AVVIA STAMPA` / `START PRINT`) |

## Installazione in 1 comando (nessun Python di sistema richiesto)

I wrapper installano `uv` e gestiscono automaticamente Python 3.12 + OpenSCAD, rilevando gli slicer già presenti sul PC (senza scaricare 200 MB inutili a scatola chiusa).

**Windows (PowerShell)**
```powershell
git clone https://github.com/TizianoCarpentieri/snapmaker_AI_Agent.git AgentStampante3D
cd AgentStampante3D
powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1
.\.venv\Scripts\activate
python scripts\u1 doctor
```

**macOS / Linux**
```bash
git clone https://github.com/TizianoCarpentieri/snapmaker_AI_Agent.git AgentStampante3D
cd AgentStampante3D
bash scripts/bootstrap.sh
source .venv/bin/activate
python scripts/u1 doctor
```

Flag opzionali del bootstrap: `--skip-apps` (solo Python `.venv`), `--install-slicer snapmaker-orca` oppure `--install-slicer orcaslicer`.

## Prima configurazione (Discovery)

```bash
python scripts/u1 discover
# Modalità Rapida (scegli un preset pronto):
python scripts/u1 init --preset snapmaker-u1
# oppure Klipper generica con auto-flatten profili slicer:
python scripts/u1 init --preset klipper-generic --name "Voron 2.4" --bed 300,300,280 --host 192.168.1.50 --autonomy 1 --auto-flatten
# oppure FDM generica Slicer-First:
python scripts/u1 init --preset fdm-generic --bed 220,220,220 --slicer prusaslicer
```

Oppure chiedi direttamente al tuo agente AI: seguirà `skills/configuring-printer/SKILL.md`.

## CLI Principale (JSON su stdout, diagnostica su stderr)

```text
python scripts/u1 doctor                  # stato ambiente, slicer, profili e tier
python scripts/u1 discover                # rileva slicer locali, preset e configurazione
python scripts/u1 init --preset ...       # crea/aggiorna .u1/profile.json e .env
python scripts/u1 profile show|set ...    # ispeziona o cambia ugello, IP, autonomy (0/1/2)
python scripts/u1 profiles sync           # appiattisce automaticamente i profili slicer locali
python scripts/u1 compile part.scad -o part.stl
python scripts/u1 preview part.stl -d preview/
python scripts/u1 dfam part.stl           # controlli DfAM deterministici sul profilo attivo
python scripts/u1 handoff part.stl -d models/nome --tool T0 --material PLA
python scripts/u1 handoff toolmap.json -d models/nome     # multicolore / multiparte
python scripts/u1 open models/nome/part.3mf               # apre lo slicer configurato
python scripts/u1 slice models/nome/part.3mf -d models/nome/slice
python scripts/u1 check-gcode models/nome/slice/part.gcode
python scripts/u1 printer status|snapshot|upload|preflight|start ...
```

## Layout del Repository

```text
AGENTS.md                contratto universale per qualsiasi LLM
agent.md                 conoscenza universale: dialogo, DfAM, safety, livelli 0/1/2
printers/                preset JSON e schede hardware (Snapmaker U1, Klipper, FDM, Bambu, Prusa, Ender-3 V3, Voron)
skills/                  9 skill universali (inclusa configuring-printer)
scripts/bootstrap.*      bootstrap 1-comando via uv (Windows, macOS, Linux)
scripts/u1               entrypoint CLI
src/u1tools/             motore Python + backends/ (none, moonraker-generic, moonraker-u1)
profiles/                profili slicer flattened (generati in profiles/local/)
tests/                   suite pytest completa
docs/                    REQUIREMENTS.md e SCEGLI_PYTHON.md
Manual_Asset/            Snapmaker U1 Quick Start Guide
```
