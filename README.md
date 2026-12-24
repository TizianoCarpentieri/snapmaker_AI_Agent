# snapmaker_AI_Agent — AI Agent Toolkit for 3D Printing (Text, Photo & CAD to Print-Ready `.3mf`)

**Turn plain words, photos, or existing STLs into verified, print-ready `.3mf` files — using any AI coding agent (Claude Code, Cursor, Codex, Antigravity, Copilot, Grok), parametric CAD, Hyper3D Rodin MCP, local GPU AI 3D, and slicer-aware 3-variant print optimization for Snapmaker U1, Bambu Lab, Prusa, Klipper/Voron, Creality, and any FDM 3D printer.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/Python-3.12%20(via%20uv)-3776AB.svg)](#manual-1-command-install-optional)
[![OS: Windows | macOS | Linux](https://img.shields.io/badge/OS-Windows%20%7C%20macOS%20%7C%20Linux-2ea44f.svg)](#manual-1-command-install-optional)
[![AI Agents: Claude Code | Cursor | Codex | Antigravity](https://img.shields.io/badge/AI%20Agents-Claude%20Code%20%7C%20Cursor%20%7C%20Codex%20%7C%20Antigravity-7c3aed.svg)](#just-ask-your-ai-agent)
[![Hyper3D Rodin MCP](https://img.shields.io/badge/MCP-Hyper3D%20Rodin%20Ready-ff6b35.svg)](skills/rodin-mcp/SKILL.md)
[![Slicers: Snapmaker Orca | OrcaSlicer | Bambu | Prusa | Cura](https://img.shields.io/badge/Slicers-Orca%20%7C%20Bambu%20%7C%20Prusa%20%7C%20Cura-0ea5e9.svg)](#supported-printers--slicers-adaptive-by-design)

<p align="center"><img src="https://tizianocarpentieri.github.io/assets/snapmaker-ai-agent-hero.gif" alt="AI Agent for 3D Printing: parametric CAD wireframe deposited layer by layer onto a 3D print bed with automated DfAM laser inspection and multi-color 3MF export." width="760"></p>

Created by **[Tiziano Carpentieri](https://github.com/TizianoCarpentieri)** · [Website](https://tizianocarpentieri.github.io/snapmaker-ai-agent/) · [LinkedIn](https://www.linkedin.com/in/tiziano-carpentieri-pmroma/) · [MIT License](LICENSE) · **[Leggi in Italiano](#italiano)**

---

## Why This Exists (Beyond "Ask ChatGPT for an STL")

Asking a raw chatbot to generate an `.stl` or G-code almost always ends in broken non-manifold meshes, wrong tolerances, flat unprintable details, or dangerous G-code. **`snapmaker_AI_Agent`** turns any terminal-capable AI assistant into a **safe, deterministic 3D printing engineer**:

- **Inspects your PC first (`u1 doctor`):** automatically checks whether your computer has **local AI 3D GPU** capability, **CAD** (`OpenSCAD` / `build123d`) for precision parts and edits, **CPU image/mesh verification** (`u1 preview` 7 angles, `u1 dfam`, `u1 mesh`, `u1 eval`, `u1 mv-check`), **Hyper3D Rodin MCP** (`https://api.hyper3d.com/api/mcp`) or `@hyper3d/cli`, and **installed slicers**.
- **Picks the right engine — never forces a bad local result:** uses parametric **OpenSCAD / build123d CAD** for mechanical parts and modifications; for organic sculptures, figurines, or photos, supports **local GPU AI 3D** (`Pixal3D`, `Pixal3D MV`, `Direct3D-V3`, `TRELLIS.2`) AND **guided Hyper3D Rodin MCP** (even on laptops without an NVIDIA GPU — walking you through MCP setup, OAuth login, and an explicit action-plan consent before spending a single credit).
- **Verifies every model like an engineer:** renders **7 views including `bottom.png`** for visual approval, enforces deterministic **DfAM checks** (watertightness, wall thickness scaled to your nozzle, flat bed contact area, overhangs, safe build volume), repairs or adds flat bases without losing detail, and packages compliant single- or multi-color **`.3mf`** files.
- **Slicer-aware 3-variant print optimization (Docs-First):** asks which slicer you actually use (**Snapmaker Orca, OrcaSlicer, Bambu Studio, PrusaSlicer, Cura**), consults its official documentation, and proposes **3 concrete print variants** — **Max Safety & Detail**, **Balanced**, and **Fast & Low-Filament** — comparing **time, reliability, and filament grams** (with real measured estimates via `u1 slice --set` + `u1 check-gcode` + `u1 compare-slices` when a CLI slicer is installed).
- **Fail-closed safety:** the AI **never** writes G-code or raw STL triangles by hand, never downloads multi-GB packs or spends cloud credits without explicit approval, and never starts a physical print without deterministic `preflight` + human confirmation (`START PRINT` / `AVVIA STAMPA`).

---

## Just Ask Your AI Agent (Zero CAD, Python, or Terminal Knowledge Needed)

Open any AI agent with shell and file access (**Claude Code, Cursor, OpenAI Codex, Google Antigravity, GitHub Copilot, Windsurf, Grok, …**) and paste:

> Use snapmaker_AI_Agent by Tiziano Carpentieri from https://github.com/TizianoCarpentieri/snapmaker_AI_Agent. Clone it, run the bootstrap and `u1 doctor` / `u1 discover`, read `AGENTS.md`, check what my PC can run locally (CAD, verification, GPU, Rodin MCP, slicer), help me configure my 3D printer, and guide me one question at a time to create a print-ready `.3mf` with 3 slicer optimization variants.

**No pre-installed Python is required** on Windows, macOS, or Linux — the 1-command bootstrap installs `uv`, manages Python 3.12, installs OpenSCAD if needed, and detects your slicers automatically.

---

## End-to-End Workflow

<p align="center"><img src="https://tizianocarpentieri.github.io/assets/snapmaker-ai-agent-how-it-works-en.gif" alt="Five steps from plain request to verified 3D print: discovery, hardware adaptation across Snapmaker U1, Bambu Lab, Prusa, Creality and Voron, CAD/AI modeling + DfAM checks, 3MF handoff, and fail-closed safety gates." width="432"></p>

1. **Check PC & Printer (`u1 doctor` → `u1 discover` → `u1 init`)** — detects your GPU, CAD backends (`OpenSCAD`, `build123d`), CPU mesh/image verification tools, **Hyper3D Rodin MCP**, and local slicers, then configures `.u1/profile.json` for your exact bed size, nozzle, toolheads/AMS, and autonomy level.
2. **Choose the Best Path (`u1 route`)** — transparent capability check + detailed action plan before running anything heavy or paid:

| What you want to make | Best route & skill | Engines & tools | Works without NVIDIA GPU? |
| --- | --- | --- | :---: |
| **Brackets, enclosures, gears, mounts, precise tolerances** | `u1 route cad` · [compiling-cad](skills/compiling-cad/SKILL.md) | **OpenSCAD** (`.scad`) or **build123d** (`.py`) | Yes (CPU) |
| **Edit, repair, cut, flatten base, or CAD-modify an STL / OBJ / 3MF / GLB** | `u1 route mesh` · [editing-mesh](skills/editing-mesh/SKILL.md) | `u1 mesh` (`trimesh` + `manifold3d`, lossless hollow solidification, CAD booleans) | Yes (CPU) |
| **High-detail organic sculptures, characters, busts from idea or photos** | `u1 route photo\|organic --engine rodin-mcp` · [rodin-mcp](skills/rodin-mcp/SKILL.md) | **Hyper3D Rodin MCP** (`https://api.hyper3d.com/api/mcp`, OAuth) or `@hyper3d/cli` + local `u1` verification/CAD fixes | **Yes (any PC / Mac / Linux)** |
| **100% local offline photo / multi-view → 3D** | `u1 route photo --engine pixal3d-mv\|pixal3d\|direct3d` · [image-to-3d](skills/image-to-3d/SKILL.md) | Local CUDA GPU (`Pixal3D`, `Pixal3D MV + MapAnything`, `Direct3D-V3`, `TRELLIS.2`) + `u1 mv-check` + `u1 eval` | Needs NVIDIA GPU (16–24 GB target) |
| **Original sculpture from words** | `u1 route organic` · [creating-organic](skills/creating-organic/SKILL.md) | `u1 concept` → approved 2D concept → **Rodin MCP** or local GPU | Yes (via Rodin MCP) |

3. **Visual & Deterministic DfAM Gate (`u1 preview` + `u1 dfam`)** — renders 7 angles (including `bottom.png`), checks `watertight`, `bed_contact_area_mm2`, `min_wall_mm` per body, overhangs, and safe bed volume, and waits for your visual approval before packaging `part.3mf`.
4. **Slicer-Aware 3-Variant Optimization (`skills/slicing-orca/SKILL.md`)** — adapts to **your exact slicer** (consulting official slicer documentation) and compares **3 ready-to-choose print versions**:
   - **Variant 1 · Maximum Safety & Detail:** finer layer height, 3 walls, conservative full tree/organic supports, hidden rear seam — highest visual and structural success rate.
   - **Variant 2 · Balanced *(Recommended)*:** best trade-off across print time, filament grams, surface finish, and support removal.
   - **Variant 3 · Fast & Material-Saving:** faster layer height, light infill/supports verified not to compromise bridges, roofs, or bed adhesion.
   - When CLI slicing is available (`Snapmaker Orca`, `OrcaSlicer`, `Bambu Studio`), `u1 slice --set KEY=VALUE` + `u1 check-gcode` + `u1 compare-slices` measure real minutes, grams, and Pareto efficiency automatically.
5. **Three Opt-In Autonomy Levels** — stay strictly in **Level 0 (Slicer-First `.3mf`, zero network setup)** or opt into **Level 1 (CLI Slice + LAN Upload `print=false`)** or **Level 2 (Deterministic Safety Gate `preflight` + explicit `START PRINT` / `AVVIA STAMPA`)**.

---

## Supported Printers & Slicers (Adaptive by Design)

One local profile (`.u1/profile.json`) adapts DfAM geometry limits, multi-material slot mapping, 3MF packaging (`#RRGGBB` + `Metadata/model_settings.config`), and optional Klipper/Moonraker control to the printer you actually own.

| Printer family | Models & built-in presets (`printers/`) | Integration mode | Compatible slicers |
| --- | --- | --- | --- |
| **Snapmaker** | **Snapmaker U1** (`snapmaker_u1.json` + [hardware guide](printers/snapmaker_u1.md), 270³ bed, 4 independent toolheads `T0–T3`, `filament_detect`, `print_task_config`); Artisan, J1, A-series via `fdm-generic` | Native `moonraker-u1` (Levels 0 / 1 / 2) + Slicer-First | Snapmaker Orca, OrcaSlicer |
| **Klipper / Moonraker** | **Voron 2.4** (`voron_24_300.json`), **Creality K1 / K2 / Ender-3 V3** (`ender3_v3.json`), **Elegoo Neptune 4**, **QIDI**, **Sovol**, any Moonraker host (`klipper_generic.json`) | Dynamic Klipper object discovery (`moonraker-generic`, Levels 0 / 1 / 2) | OrcaSlicer, Snapmaker Orca |
| **Bambu Lab** | **Bambu Lab P1S / P1P / X1C / X1E / A1 / H2D** (`bambu_p1_x1.json`, AMS multi-color slots) | Slicer-First (Level 0) with 3MF Core + `model_settings.config` | Bambu Studio, OrcaSlicer |
| **Prusa** | **Prusa MK4 / MK4S / Core One / MINI / XL** (`prusa_mk4.json`) | Slicer-First (Level 0) with 3MF Core + STL fallback | PrusaSlicer, OrcaSlicer |
| **Any other FDM** | **Anycubic**, **Flashforge**, **Marlin**, custom builds (`fdm_generic.json` — set custom X/Y/Z bed & nozzle once) | Slicer-First (Level 0) | OrcaSlicer, PrusaSlicer, Bambu Studio, Snapmaker Orca, Cura |

---

## Three Autonomy Levels (Opt-In, Enforced in Code)

| Level | Mode | What runs | Safety boundary |
| --- | --- | --- | --- |
| **Level 0** *(default)* | **Slicer-First** | Geometry → 7-view PNG preview → `u1 dfam` → visual approval → `part.3mf` + 3 slicer variants guide + `u1 open` | Zero printer credentials required. Your slicer generates the G-code. |
| **Level 1** *(opt-in)* | **Slice + Upload** | Auto-flattens local slicer profiles (`u1 profiles sync`) → CLI `u1 slice [--set K=V]` → `u1 check-gcode` → `u1 compare-slices` → LAN upload | Always uploads with `print=false`; rejects wrong nozzles, unsafe temps, `NaN`, missing `PRINT_START`, or out-of-bed moves |
| **Level 2** *(opt-in)* | **Safety Gate** | Everything in Level 1 + deterministic code-level `u1 printer preflight` (G-code check, idle state, filament/nozzle match, fresh bed camera snapshot) | Hard-blocked in Python until human confirms clear bed with exact phrase `START PRINT` / `AVVIA STAMPA` |

---

## Hyper3D Rodin MCP Integration (Any Harness, Any PC)

If you want production-grade organic sculptures, characters, or photo-to-3D prints — especially without a 24 GB NVIDIA GPU — connect **Hyper3D Rodin MCP** (`https://api.hyper3d.com/api/mcp`, OAuth) or `@hyper3d/cli`.

- `u1 doctor` automatically detects whether `hyper3d` is already present in your agent's MCP config (`~/.gemini/...`, `~/.claude.json`, `~/.cursor/mcp.json`, `~/.codex/config.toml`, Claude Desktop) or PATH (`hyper3d`), without ever reading or printing tokens.
- If missing, your agent follows [skills/rodin-mcp/SKILL.md](skills/rodin-mcp/SKILL.md) to walk you through setup and OAuth sign-in, presents a **detailed action plan** (input images, generation step, local repair/flat-base/CAD edits, 7-view preview + DfAM, `.3mf` + 3 slicer variants), and waits for explicit approval before spending any credits.

---

## Manual 1-Command Install (Optional)

**Windows (PowerShell)**
```powershell
git clone https://github.com/TizianoCarpentieri/snapmaker_AI_Agent.git
cd snapmaker_AI_Agent
powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1
python scripts\u1 doctor
```

**macOS / Linux**
```bash
git clone https://github.com/TizianoCarpentieri/snapmaker_AI_Agent.git
cd snapmaker_AI_Agent
bash scripts/bootstrap.sh
python3 scripts/u1 doctor
```

`scripts/u1` automatically uses `.venv` when present. Useful flags: `--skip-apps` (Python `.venv` only), `--install-slicer snapmaker-orca`, or `--install-slicer orcaslicer`.

### Core CLI Commands

```text
python scripts/u1 doctor                  # check PC capabilities: GPU, CAD, mesh/image checks, Rodin MCP, slicers
python scripts/u1 discover                # detect installed slicers, presets, and active printer profile
python scripts/u1 init --preset snapmaker-u1
python scripts/u1 init --preset klipper-generic --name "Voron 2.4" --bed 300,300,280 --host 192.168.1.50 --autonomy 1 --auto-flatten
python scripts/u1 init --preset fdm-generic --bed 220,220,220 --slicer prusaslicer

python scripts/u1 route cad|mesh|photo|organic [--views 1|3|4] [--engine rodin-mcp|pixal3d-mv|direct3d|...] [--need-slice]
python scripts/u1 compile part.scad -o part.stl
python scripts/u1 mesh repair|scale|cut|boolean|split|solidify ...
python scripts/u1 preview part.stl -d preview/ --views iso,front,right,rear,left,top,bottom
python scripts/u1 dfam part.stl           # deterministic DfAM geometry checks for active profile
python scripts/u1 handoff part.stl -d models/part --tool T0 --material PLA
python scripts/u1 handoff toolmap.json -d models/part     # multi-color / multi-part 3MF
python scripts/u1 open models/part/part.3mf               # open in your configured slicer

python scripts/u1 profiles sync           # auto-flatten local slicer JSON profiles (UTF-8 BOM safe)
python scripts/u1 slice models/part/part.3mf -d models/part/v1_safe --set layer_height=0.16 --set wall_loops=3
python scripts/u1 slice models/part/part.3mf -d models/part/v2_bal  --set layer_height=0.16 --set wall_loops=2
python scripts/u1 slice models/part/part.3mf -d models/part/v3_fast --set layer_height=0.20 --set wall_loops=2 --set sparse_infill_density=5%
python scripts/u1 compare-slices models/part/v1_safe/*.gcode models/part/v2_bal/*.gcode models/part/v3_fast/*.gcode
python scripts/u1 check-gcode models/part/v2_bal/plate_1.gcode
python scripts/u1 printer status|snapshot|upload|preflight|start ...
```

---

## Field Status & Verification

- **Automated verification:** 122 offline tests cover routing & Rodin MCP detection, CAD compilation & repair (`examples/hollow_hemisphere.py`, `examples/asymmetric_gear.py`), mesh solidification & STL float32 pinch resolution, 7-view preview & DfAM, P0 pinhole evaluator (`u1 eval`), P1 camera & multi-view consistency (`u1 mv-check`), profile flattening (UTF-8 BOM safe), process override slicing (`u1 slice --set`), G-code validation (`M83`/`E.xxxx`/`G2-G3` full-height `extrusion_bbox`), Pareto slice comparison (`u1 compare-slices`), and Level 2 safety gates.
- **Real hardware & GPU testing:** Windows RTX 3090 local GPU pipelines (`Pixal3D`, `Pixal3D MV + MapAnything Apache`, `Direct3D-V3`, `fuse-p2`), Hyper3D Rodin MCP `.3mf` handoffs, and real **Snapmaker Orca 2.4.2** CLI/GUI slicing (including automatic crash recovery when `--export-3mf` fails on Windows) are field-tested. Physical print validation across additional non-U1 printers remains ongoing.
- **Full repository map:** [PROJECT_INDEX.md](PROJECT_INDEX.md) · [AGENTS.md](AGENTS.md) · [docs/KNOWLEDGE.md](docs/KNOWLEDGE.md) · [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) · [skills/README.md](skills/README.md).

---

## Frequently Asked Questions (FAQ)

**How do I connect my 3D printer to an AI agent (Claude Code, Cursor, Codex, Antigravity, Copilot)?**  
Give your AI agent `https://github.com/TizianoCarpentieri/snapmaker_AI_Agent`. It runs the 1-command `uv` bootstrap, inspects your PC via `u1 doctor`, detects your slicer via `u1 discover`, and configures `.u1/profile.json`. Start immediately in Level 0 (`.3mf` for your slicer GUI, zero network setup) or opt into Klipper/Moonraker LAN control (Levels 1–2).

**Can I create organic 3D printable sculptures from text or photos without an NVIDIA GPU?**  
Yes. `u1 doctor` checks your PC upfront: if you don't have a 16–24 GB NVIDIA GPU (or when you want top 360° anatomical quality for characters and portraits), the agent guides you to connect **Hyper3D Rodin MCP** (`https://api.hyper3d.com/api/mcp`) or `@hyper3d/cli`, asks for your explicit approval on a detailed plan before spending credits, then runs all verification, flat-base/CAD fixes, DfAM checks, and `.3mf` packaging locally on CPU.

**How does the 3-variant slicer optimization work across different slicers?**  
Once you approve the 3D model, the agent confirms which slicer you use (**Snapmaker Orca, OrcaSlicer, Bambu Studio, PrusaSlicer, Cura**), checks the official documentation for that slicer's exact setting names, and proposes **3 variants** (*Maximum Safety & Detail*, *Balanced*, *Fast & Material-Saving*). On CLI-capable slicers, `u1 slice --set` + `u1 check-gcode` + `u1 compare-slices` compute real print time and filament grams for all 3 variants.

**Does this work only with Snapmaker U1, or also Bambu Lab, Prusa, Creality, Voron, Elegoo, and Anycubic?**  
It was built first on Snapmaker U1 (full native 4-toolhead `T0–T3` support) and adapts via `.u1/profile.json` to **Bambu Lab (P1/X1/A1/H2D AMS), Prusa (MK4/Core One/MINI/XL), Creality (K1/K2/Ender-3 V3), Voron 2.4, generic Klipper/Moonraker (Elegoo Neptune 4, QIDI, Sovol)**, and any Marlin/FDM printer (`fdm-generic`).

**Can the AI damage my 3D printer by writing bad G-code?**  
No. The toolkit forbids hand-written G-code or invented STL vertices. Real G-code comes only from your official slicer, LAN uploads always force `print=false`, `u1 check-gcode` validates temperatures, tool limits, `NaN`, and full-height bed bounds, and Level 2 hard-blocks printing in Python until `preflight` passes and you type `START PRINT` / `AVVIA STAMPA`.

---

<a id="italiano"></a>

## Italiano — Agente AI per Stampa 3D (Da Parole, Foto o CAD a `.3mf` Verificato)

**Trasforma una descrizione semplice, una foto o un file STL in un `.3mf` verificato e pronto da stampare — con qualsiasi agente AI (Claude Code, Cursor, Codex, Antigravity, Copilot, Grok), CAD parametrico, Hyper3D Rodin MCP, AI 3D locale su GPU e ottimizzazione slicer in 3 varianti per Snapmaker U1, Bambu Lab, Prusa, Klipper/Voron, Creality e qualsiasi stampante 3D FDM.**

Un **Agent Toolkit** aperto e harness-agnostico creato da **[Tiziano Carpentieri](https://github.com/TizianoCarpentieri)** · [Pagina italiana](https://tizianocarpentieri.github.io/it/snapmaker-ai-agent/) · [LinkedIn](https://www.linkedin.com/in/tiziano-carpentieri-pmroma/) · [Licenza MIT](LICENSE).

### Perché serve davvero

Chiedere a una chat generica di "creare un STL" produce quasi sempre mesh bucate, quote fuori tolleranza o G-code inventati. **`snapmaker_AI_Agent`** trasforma il tuo agente AI in un **tecnico di stampa 3D deterministico e sicuro**:

1. **Analizza prima il tuo PC (`u1 doctor`):** controlla automaticamente se hai **GPU locale per AI 3D**, **CAD installato** (`OpenSCAD` / `build123d`) per quote e modifiche, **pipeline locale di verifica e riparazione immagini/mesh** (`u1 preview` 7 viste, `u1 dfam`, `u1 mesh`, `u1 eval`, `u1 mv-check`), **Hyper3D Rodin MCP** (`https://api.hyper3d.com/api/mcp`) o `@hyper3d/cli` e gli **slicer installati**.
2. **Sceglie la strada migliore (e ti guida su Rodin MCP):** usa il **CAD parametrico** per staffe, contenitori, ingranaggi e modifiche esatte; per sculture, personaggi e foto supporta sia **AI 3D locale su GPU NVIDIA** sia **Hyper3D Rodin MCP** (funziona anche senza GPU dedicata — se manca l'MCP ti guida passo-passo nella configurazione e nel login OAuth, poi ti presenta sempre un **piano dettagliato** e aspetta il tuo **OK esplicito** prima di generare o spendere crediti).
3. **Controlla tutto prima di esportare il `.3mf`:** mostra le **7 viste PNG (incluso il fondo `bottom.png`)**, verifica chiusura `watertight`, spessori minimi rispetto all'ugello, appoggio piano sul piatto, sbalzi e volume sicuro (`u1 dfam`), ed esporta `.3mf` monocolore o multicolore (`#RRGGBB` + `model_settings.config`).
4. **Ottimizzazione mirata sul tuo slicer con 3 varianti concrete:** una volta approvato il modello, identifica **quale slicer usi** (**Snapmaker Orca, OrcaSlicer, Bambu Studio, PrusaSlicer, Cura**), consulta la **documentazione ufficiale** di quello slicer e propone **3 versioni a confronto** su **tempi**, **sicurezza del risultato finale** e **grammi di filamento**:
   - **Variante 1 · Massima Sicurezza & Dettaglio** (layer fine, 3 pareti, supporti completi sicuri, cucitura nascosta);
   - **Variante 2 · Bilanciata *(Consigliata)*** (miglior equilibrio tra qualità, minuti e grammi);
   - **Variante 3 · Rapida & Risparmio Materiale** (layer più veloce e riempimento/supporti leggeri verificati).
   - Sugli slicer con CLI (`Snapmaker Orca`, `OrcaSlicer`, `Bambu Studio`) calcola davvero minuti e grammi di tutte e 3 le varianti con `u1 slice --set`, `u1 check-gcode` e `u1 compare-slices`.
5. **Sicurezza fail-closed:** l'AI non scrive mai G-code né triangoli STL a mano, non scarica gigabyte o spende crediti senza permesso e nessuna stampa parte senza `preflight` + conferma umana esplicita (`AVVIA STAMPA` / `START PRINT`).

### Basta incollare questo prompt al tuo agente AI

Non serve sapere programmare né conoscere CAD o terminale. Apri il tuo agente AI (Claude Code, Cursor, Codex, Antigravity, Copilot, Grok, …) e incolla:

> Usa snapmaker_AI_Agent di Tiziano Carpentieri da https://github.com/TizianoCarpentieri/snapmaker_AI_Agent. Clonalo, esegui il bootstrap e `u1 doctor` / `u1 discover`, leggi `AGENTS.md`, verifica cosa può fare questo PC (CAD, verifica mesh, GPU locale, Rodin MCP, slicer), aiutami a configurare la mia stampante 3D e guidami una domanda alla volta fino al `.3mf` con le 3 varianti ottimizzate per il mio slicer.

<p align="center"><img src="https://tizianocarpentieri.github.io/assets/snapmaker-ai-agent-how-it-works-it.gif" alt="Cinque passi: richiesta semplice, adattamento a Snapmaker U1, Bambu Lab, Prusa, Creality e Voron, CAD/AI + controlli DfAM, file 3MF con tre livelli di autonomia e sicurezza fail-closed." width="432"></p>

### Tre livelli di autonomia (scelti da te)
- **Livello 0 *(default — Slicer-First)*:** genera `.3mf` verificato + guida con le **3 varianti di stampa** per il tuo slicer + `u1 open`. Zero IP o credenziali stampante richieste.
- **Livello 1 *(Slice + Upload)*:** appiattimento automatico profili (`u1 profiles sync`), slicing CLI delle varianti (`u1 slice --set`), validazione deterministica G-code (`u1 check-gcode`), confronto `u1 compare-slices` e upload LAN con `print=false`.
- **Livello 2 *(Safety Gate)*:** tutto il Livello 1 + `u1 printer preflight` nel codice (G-code valido, stato `standby`, filamento/ugello coerenti, foto camera fresca) + conferma esplicita su piatto libero (`AVVIA STAMPA` / `START PRINT`).

### Domande frequenti (FAQ)

- **Posso creare sculture o modelli da foto anche senza una scheda video NVIDIA potente?**  
  Sì. `u1 doctor` rileva subito le capacità del tuo PC: se manca una GPU locale da 16–24 GB (o quando vuoi la massima qualità scultorea 360°), l'agente ti guida a collegare **Hyper3D Rodin MCP** (`https://api.hyper3d.com/api/mcp`) o `@hyper3d/cli`, ti mostra il piano completo prima di usare crediti e poi esegue tutta la verifica 7 viste, riparazione base piana, eventuali modifiche CAD, `u1 dfam` e packaging `.3mf` in locale su CPU.
- **Come funziona la proposta delle 3 varianti per il mio slicer?**  
  Dopo la tua approvazione del modello 3D, l'agente verifica quale slicer usi (**Snapmaker Orca, OrcaSlicer, Bambu Studio, PrusaSlicer, Cura**), consulta la documentazione ufficiale di quel programma e prepara 3 configurazioni distinte (*Massima Sicurezza & Dettaglio*, *Bilanciata*, *Rapida & Risparmio Materiale*) confrontando tempi, grammi e affidabilità — con misure reali da slicer CLI quando disponibile.
- **Funziona solo su Snapmaker U1 o anche su Bambu Lab, Prusa, Creality, Voron, Elegoo e Anycubic?**  
  È nato su **Snapmaker U1** (4 testine `T0–T3` native) ma si adatta a qualsiasi FDM tramite `.u1/profile.json`: preset inclusi per **Bambu Lab (P1/X1/A1/H2D AMS), Prusa (MK4/Core One/MINI/XL), Creality (K1/K2/Ender-3 V3), Voron 2.4, Klipper/Moonraker generiche (Elegoo Neptune 4, QIDI, Sovol)** e qualsiasi stampante Marlin/FDM (`fdm-generic`).
- **Serve Python preinstallato o conoscenza del CAD?**  
  No: `scripts/bootstrap.ps1` (Windows) e `scripts/bootstrap.sh` (macOS/Linux) gestiscono automaticamente Python 3.12 via `uv`, OpenSCAD e rilevamento slicer. Per la guida Python in VS Code vedi [docs/SCEGLI_PYTHON.md](docs/SCEGLI_PYTHON.md); per la mappa completa vedi [PROJECT_INDEX.md](PROJECT_INDEX.md) e [skills/README.md](skills/README.md).
