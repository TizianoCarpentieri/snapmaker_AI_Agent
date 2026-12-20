# snapmaker_AI_Agent

**Describe a part in plain words. Get a verified, print-ready `.3mf` — for Snapmaker U1 and any FDM 3D printer.**

<p align="center"><img src="https://tizianocarpentieri.github.io/assets/snapmaker-ai-agent-hero.gif" alt="A cyan parametric CAD wireframe crosses a glowing hotend line and is deposited layer by layer onto a 3D print bed, followed by a DfAM laser check." width="760"></p>

An open **Agent Toolkit** with a CLI, 12 universal skills and printer presets. Start with dimensions, an existing mesh, photos or a sculpture concept. Review the geometry and print checks before exporting the `.3mf`. Built for **Snapmaker U1** and adaptable to other FDM printers.

Created by **[Tiziano Carpentieri](https://github.com/TizianoCarpentieri)** · [Website](https://tizianocarpentieri.github.io/snapmaker-ai-agent/) · [LinkedIn](https://www.linkedin.com/in/tiziano-carpentieri-pmroma/) · [MIT license](LICENSE) · [Italiano](#italiano)

---

## Just ask your AI agent

You do not need to know CAD, Python, or terminal syntax. Open your AI agent (Claude Code, Codex, Cursor, Antigravity, Copilot, Grok, …) and paste:

> Use snapmaker_AI_Agent by Tiziano Carpentieri from https://github.com/TizianoCarpentieri/snapmaker_AI_Agent. Clone it, run the bootstrap and `u1 discover`, read `AGENTS.md`, then help me configure my 3D printer and design my first printable part one question at a time.

Your agent needs shell and local file access (Windows, macOS, or Linux). **No pre-installed system Python is required** — the 1-command bootstrap installs `uv`, manages Python 3.12, installs OpenSCAD if missing, and detects your installed slicers automatically.

---

## How it works

<p align="center"><img src="https://tizianocarpentieri.github.io/assets/snapmaker-ai-agent-how-it-works-en.gif" alt="Five steps: plain request to real dimensions, fluid adaptation across Snapmaker U1, Bambu Lab, Prusa, Creality and Voron, parametric CAD plus 3D layer build and DfAM laser check, 3MF packaging with three autonomy levels, and fail-closed safety gates." width="432"></p>

1. **Describe what you need** — plain words, a photo, or a few dimensions. The agent asks one simple question at a time.
2. **Fluid hardware adaptation** — `u1 discover` detects local slicers and sets up `.u1/profile.json` for your exact bed volume, nozzle diameter, toolheads/AMS, and backend.
3. **Choose the source** — use CAD for precise dimensions, CPU mesh edits for STL/OBJ/3MF, or shape-only reconstruction for photos and approved 2D concepts. Inspect previews, walls, overhangs, footprint and build volume.
4. **Compliant `.3mf` handoff** — packages single or multi-color/multi-part `.3mf` (`#RRGGBB` + `Metadata/model_settings.config`) with a slicer-specific step-by-step guide and opens your slicer (`u1 open`).
5. **Fail-closed safety** — the AI never invents G-code or raw STL triangles by hand, and no print can ever start without explicit human confirmation.

---

## Supported Printers & Slicers (adaptive by design)

`snapmaker_AI_Agent` is **liquid**: one local profile (`.u1/profile.json`) adapts DfAM geometry limits, multi-material slot mapping, 3MF packaging, and optional network control to the printer you actually own.

| Printer family | Models & presets (`printers/`) | Integration mode | Compatible slicers |
| --- | --- | --- | --- |
| **Snapmaker** | **Snapmaker U1** (`snapmaker_u1.json` + hardware guide, 270³ bed, 4 independent toolheads `T0–T3`, `filament_detect`, `print_task_config`); Artisan, J1, A-series via `fdm-generic` | Native `moonraker-u1` (Levels 0 / 1 / 2) + Slicer-First | Snapmaker Orca, OrcaSlicer |
| **Klipper / Moonraker** | **Voron 2.4** (`voron_24_300.json`), **Creality K1 / K2 / Ender-3 V3** (`ender3_v3.json`), **Elegoo Neptune 4**, **QIDI**, **Sovol**, any Moonraker host (`klipper_generic.json`) | Dynamic Klipper object discovery (`moonraker-generic`, Levels 0 / 1 / 2) | OrcaSlicer, Snapmaker Orca |
| **Bambu Lab** | **Bambu Lab P1S / P1P / X1C / X1E / A1 / H2D** (`bambu_p1_x1.json`, AMS multi-color slots) | Slicer-First (Level 0) with 3MF Core + `model_settings.config` | Bambu Studio, OrcaSlicer |
| **Prusa** | **Prusa MK4 / MK4S / Core One / MINI / XL** (`prusa_mk4.json`) | Slicer-First (Level 0) with 3MF Core + STL fallback | PrusaSlicer, OrcaSlicer |
| **Any other FDM** | **Anycubic**, **Flashforge**, **Marlin**, custom builds (`fdm_generic.json` — set custom X/Y/Z bed & nozzle once) | Slicer-First (Level 0) | OrcaSlicer, PrusaSlicer, Bambu Studio, Snapmaker Orca, Cura |

---

## Three Autonomy Levels (opt-in)

| Level | Mode | What runs | Safety boundary |
| --- | --- | --- | --- |
| **Level 0** *(default)* | **Slicer-First** | Geometry → PNG preview → `u1 dfam` → visual approval → `part.3mf` + guide card + `u1 open` | No printer credentials needed. Your slicer generates the G-code. |
| **Level 1** *(opt-in)* | **Slice + Upload** | Auto-flattens local slicer profiles (`u1 profiles sync`) → CLI `u1 slice` → `u1 check-gcode` → human time/grams summary → LAN upload | Always uploads with `print=false`; rejects wrong nozzles, unsafe temps, NaN, or out-of-bed moves |
| **Level 2** *(opt-in)* | **Safety Gate** | Everything in Level 1 + deterministic code-level `u1 printer preflight` (G-code check, idle state, filament/nozzle match, fresh bed camera snapshot) | Hard-blocked in Python until human confirms clear bed with exact phrase `START PRINT` / `AVVIA STAMPA` |

---

## Manual 1-command install (optional)

If you prefer running setup yourself (Windows, macOS, or Linux — no system Python required):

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

`scripts/u1` automatically uses `.venv` when present — you do not need to manually activate the virtual environment. Useful bootstrap flags: `--skip-apps` (Python `.venv` only), `--install-slicer snapmaker-orca`, or `--install-slicer orcaslicer`.

### Pick a workflow

Use `python scripts/u1 route cad`, `route mesh`, `route photo --views 3` or `route organic` to check this computer. Install `cad` (build123d) or `mesh-edit` (voxel remeshing) with `python scripts/u1 setup-pack PACK`. Mesh previews and ordinary edits work on CPU. The bootstrap includes no AI runtime or weights.

The optional `ai3d-local` pack uses TRELLIS.2 via trellis.cpp. Multiple views need `--multiview` and a CUDA build toolchain. The separate `ai3d-cloud` pack sends cutouts to fal.ai only with per-job consent and may incur charges. See the [route map](PROJECT_INDEX.md) and [Windows installation and license notes](docs/REQUIREMENTS.md).

### Quick printer setup & CLI

```text
python scripts/u1 discover                # detect installed slicers, presets, and active profile
python scripts/u1 init --preset snapmaker-u1
python scripts/u1 init --preset klipper-generic --name "Voron 2.4" --bed 300,300,280 --host 192.168.1.50 --autonomy 1 --auto-flatten
python scripts/u1 init --preset fdm-generic --bed 220,220,220 --slicer prusaslicer

python scripts/u1 doctor                  # check environment, slicer, profiles, and tiers
python scripts/u1 profile show|set ...    # inspect or change nozzle, IP, or autonomy (0/1/2)
python scripts/u1 profiles sync           # auto-flatten local slicer JSON profiles for CLI slicing
python scripts/u1 compile part.scad -o part.stl
python scripts/u1 preview part.stl -d preview/
python scripts/u1 dfam part.stl           # deterministic DfAM geometry checks for active profile
python scripts/u1 handoff part.stl -d models/part --tool T0 --material PLA
python scripts/u1 handoff toolmap.json -d models/part     # multi-color / multi-part 3MF
python scripts/u1 open models/part/part.3mf               # open in your configured slicer
python scripts/u1 slice models/part/part.3mf -d models/part/slice
python scripts/u1 check-gcode models/part/slice/part.gcode
python scripts/u1 printer status|snapshot|upload|preflight|start ...
```

---

## Field status & limits

- **Field & offline verification:** Offline suites cover CAD handoff, mesh repair/solidification, preview and DfAM, routing, provider simulations, profile flattening, G-code validation and safety gates. RTX 3090 Windows setup, `trellis.cpp` multi-view build (`6b9d57fb`), local TRELLIS.2 / Pixal3D / Direct3D-V3 inference, lossless hollow-shell solidification (`u1 mesh solidify`), `post-replay` QEM decimation, and real Snapmaker Orca 2.4.2 CLI/GUI slicing + `u1 check-gcode` + `u1 compare-slices` are field-tested; paid cloud execution and physical print outcomes remain open.
- **Built first on Snapmaker U1:** Snapmaker U1 hardware rules and multi-toolhead constraints are backed by official Snapmaker documentation and live U1 references.
- **Open field validation:** Multi-brand presets (`bambu_p1_x1`, `prusa_mk4`, `ender3_v3`, `voron_24_300`, `klipper_generic`, `fdm_generic`) and generic Moonraker discovery are implemented and tested via automated suites; live physical print validation across non-U1 hardware is ongoing.
- **Repository map:** see [PROJECT_INDEX.md](PROJECT_INDEX.md) and [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md).

---

## Frequently Asked Questions (FAQ)

**How do I connect my 3D printer to an AI agent (Claude Code, Cursor, Codex, Copilot, Antigravity)?**  
Give your AI agent the link `https://github.com/TizianoCarpentieri/snapmaker_AI_Agent`. It clones the toolkit, runs the 1-command `uv` bootstrap, detects your local slicer via `u1 discover`, and guides you through setting up your printer profile. You can start immediately in Level 0 (Slicer-First `.3mf`, zero network setup) or opt into Klipper/Moonraker LAN control (Levels 1–2).

**Does this work only with Snapmaker U1, or also with Bambu Lab, Prusa, Creality, Elegoo, Voron, or Anycubic?**  
It was born on Snapmaker U1 (with full native 4-toolhead support), and it is designed to be adaptive across any FDM 3D printer. Built-in presets cover Snapmaker U1, Bambu Lab (P1/X1/A1/H2D), Prusa (MK4/Core One/MINI/XL), Creality (K1/K2/Ender-3 V3), Voron 2.4, generic Klipper/Moonraker printers (Elegoo Neptune 4, QIDI, Sovol), and any Marlin/FDM printer via `fdm-generic`.

**Can an AI agent generate 3D printable STL or 3MF files if I don't know CAD or OpenSCAD?**  
Yes. You describe the object in plain language (optionally with a photo or rough measurements). The agent asks one simple question at a time, writes parametric OpenSCAD/CAD code, compiles the mesh, renders 4-view PNG previews for your approval, checks wall thickness and bed fit (DfAM), and outputs a ready-to-print `.3mf`.

**Can the AI damage my 3D printer by writing bad G-code?**  
No. The toolkit forbids the LLM from writing G-code or raw STL triangles by hand. Real G-code is generated only by your official slicer (Snapmaker Orca, OrcaSlicer, Bambu Studio, PrusaSlicer, or Cura). Even in opt-in network mode, uploads default to `print=false`, `u1 check-gcode` validates temperatures and travel limits, and Level 2 requires deterministic `preflight` checks plus an explicit human `START PRINT` confirmation.

**Do I need Python installed on Windows, macOS, or Linux?**  
No. `scripts/bootstrap.ps1` (Windows) and `scripts/bootstrap.sh` (macOS/Linux) install `uv` and manage an isolated Python 3.12 `.venv` automatically, and `scripts/u1` uses `.venv` without manual activation.

---

<a id="italiano"></a>

## Italiano

**Descrivi un pezzo a parole. Ottieni un `.3mf` verificato e pronto da stampare — per Snapmaker U1 e qualsiasi stampante 3D FDM.**

Un **Agent Toolkit** aperto e agnostico rispetto all'harness creato da **[Tiziano Carpentieri](https://github.com/TizianoCarpentieri)** · [Pagina italiana](https://tizianocarpentieri.github.io/it/snapmaker-ai-agent/) · [LinkedIn](https://www.linkedin.com/in/tiziano-carpentieri-pmroma/) · [Licenza MIT](LICENSE).

Nato su **Snapmaker U1** e progettato per essere **fluido e adattivo**: stessi comandi e stessi controlli di sicurezza su **Snapmaker (U1, Artisan, J1, serie A), Klipper/Moonraker (Voron, Creality K1/K2/Ender-3 V3, Elegoo Neptune 4, QIDI, Sovol), Bambu Lab (P1/X1/A1/H2D), Prusa (MK4/Core One/MINI/XL)** e qualsiasi stampante FDM o slicer (**Snapmaker Orca, OrcaSlicer, Bambu Studio, PrusaSlicer, Cura**).

### Basta chiederlo al tuo agente AI

Non serve conoscere CAD, Python o il terminale. Apri il tuo agente AI (Claude Code, Codex, Cursor, Antigravity, Copilot, Grok, …) e incolla:

> Usa snapmaker_AI_Agent di Tiziano Carpentieri da https://github.com/TizianoCarpentieri/snapmaker_AI_Agent. Clonalo, esegui il bootstrap e `u1 discover`, leggi `AGENTS.md`, poi aiutami a configurare la mia stampante 3D e a progettare il mio primo pezzo stampabile una domanda alla volta.

Serve solo un agente AI con accesso a terminale e file locali (Windows, macOS o Linux). **Non serve Python preinstallato**: il bootstrap usa `uv` per gestire Python 3.12, OpenSCAD e rilevare gli slicer già presenti sul PC.

### Come funziona

<p align="center"><img src="https://tizianocarpentieri.github.io/assets/snapmaker-ai-agent-how-it-works-it.gif" alt="Cinque passi: richiesta semplice trasformata in quote reali, adattamento fluido tra Snapmaker U1, Bambu Lab, Prusa, Creality e Voron, codice CAD parametrico con deposizione 3D e scansione DfAM, file 3MF con tre livelli di autonomia, e controlli di sicurezza con conferma umana." width="432"></p>

1. **Parti da una frase semplice**, una foto o poche misure in millimetri: l'agente fa una domanda alla volta, senza gergo inutile.
2. **Si adatta alla tua stampante**: `u1 discover` rileva lo slicer locale e configura `.u1/profile.json` con volume piatto, ugello, testine/AMS e backend.
3. **Scegli il percorso** con `u1 route cad|mesh|photo|organic`. Parti dalle quote, da una mesh, da foto oppure da un concept approvato. Confronta le viste PNG e verifica solidità, pareti, sbalzi e appoggio.
4. **Consegna `.3mf` e 3 livelli di autonomia (opt-in)**:
   - **Livello 0 (default — Slicer-First):** `part.3mf` multicolore/multiparte + scheda guidata per il tuo slicer + `u1 open`. Nessun IP o API richiesta.
   - **Livello 1 (Slice + Upload):** appiattimento automatico profili locali (`u1 profiles sync`), slicing CLI, validazione deterministica del G-code (`u1 check-gcode`), riepilogo umano tempi/grammi e upload LAN con `print=false`.
   - **Livello 2 (Safety Gate):** tutto il Livello 1 + `u1 printer preflight` nel codice (G-code valido, stato `standby`, filamento/ugello coerenti, foto camera fresca) + conferma umana esplicita su piatto libero (`AVVIA STAMPA` / `START PRINT`).
5. **Sicurezza rigida**: l'AI non scrive mai G-code né triangoli STL a mano, e nessuna stampa può partire senza conferma esplicita.

Per la mappa completa dei file e dei comandi vedi [PROJECT_INDEX.md](PROJECT_INDEX.md), [AGENTS.md](AGENTS.md) e [docs/SCEGLI_PYTHON.md](docs/SCEGLI_PYTHON.md).

### Qualità e risparmio di materiale

Per una scultura, scegli il concept prima della ricostruzione e approva le superfici prima di confrontare i consumi. Il [collaudo sulla RTX 3090](docs/REQUIREMENTS.md) distingue foto singola e viste multiple. Il cloud è facoltativo e a pagamento.

Per provare una sfera di diametro 80 mm, [l'esempio CAD](examples/hollow_hemisphere.py) genera una calotta con parete da 1,6 mm. Il passaggio di riparazione elimina eventuali triangoli degeneri ai poli. Verifica sia la faccia inferiore sia la chiusura della cupola nello slicer.

```bash
python scripts/u1 setup-pack cad
python scripts/u1 compile examples/hollow_hemisphere.py -o models/calotta/raw.stl
python scripts/u1 mesh repair models/calotta/raw.stl -o models/calotta/part.stl
python scripts/u1 preview models/calotta/part.stl --views iso,bottom,front
python scripts/u1 dfam models/calotta/part.stl
```

Per la sfera completa considera **due** metà e la giunzione all'equatore. La diagnosi degli sbalzi segnala la parte interna della cupola. Confronta a parità di finitura qualità, supporti, grammi e tempo tramite [`u1 compare-slices`](skills/slicing-orca/SKILL.md). Il volume della mesh da solo non dà il consumo di filamento.

### Domande frequenti (FAQ)

- **Come collego la mia stampante 3D a un agente AI (Claude Code, Cursor, Codex, Copilot, Antigravity)?**  
  Dai al tuo agente AI il link `https://github.com/TizianoCarpentieri/snapmaker_AI_Agent`. Clona il toolkit, esegue il bootstrap automatico con `uv`, rileva il tuo slicer locale con `u1 discover` e ti guida a configurare il profilo della stampante. Puoi iniziare subito in Livello 0 (`.3mf` pronto per lo slicer, zero configurazione di rete) oppure attivare l'integrazione LAN Klipper/Moonraker (Livelli 1–2).
- **Funziona solo con Snapmaker U1 o anche con Bambu Lab, Prusa, Creality, Elegoo, Voron e altre FDM?**  
  È nato su Snapmaker U1 (supporto nativo completo a 4 testine), ma è progettato per adattarsi a qualsiasi stampante 3D FDM: include preset per Snapmaker U1, Bambu Lab (P1/X1/A1/H2D), Prusa (MK4/Core One/MINI/XL), Creality (K1/K2/Ender-3 V3), Voron 2.4, qualsiasi stampante Klipper/Moonraker (Elegoo Neptune 4, QIDI, Sovol) e qualsiasi Marlin/FDM via `fdm-generic`.
- **Serve conoscere CAD, OpenSCAD o Python?**  
  No. Descrivi il pezzo a parole (o con una foto/misure): l'agente genera il CAD parametrico, ti mostra le anteprime 3D, controlla spessori e dimensioni del piatto (DfAM) e prepara il `.3mf`. Il bootstrap gestisce Python 3.12 in automatico tramite `uv`.
- **L'AI può danneggiare la stampante scrivendo G-code sbagliato?**  
  No: il toolkit vieta all'AI di inventare G-code a mano. Il G-code nasce solo dal tuo slicer ufficiale (Snapmaker Orca, OrcaSlicer, Bambu Studio, PrusaSlicer, Cura), l'upload di rete usa sempre `print=false`, e l'avvio stampa (Livello 2) è bloccato nel codice finché `preflight` non è verde e l'umano non conferma esplicitamente con `AVVIA STAMPA` / `START PRINT`.
