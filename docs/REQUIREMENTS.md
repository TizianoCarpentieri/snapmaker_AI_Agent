# Requirements — ambiente replicabile + toolchain LLM

Obiettivo: da un clone della repo, un umano **e** un LLM devono poter chiudere il loop CAD sulla Snapmaker U1 senza indovinare flag, path o limiti macchina.

I vincoli hardware (270³ mm, T0–T3, 300 °C, …) non sono ripetuti qui: stanno in [`agent.md`](../agent.md).

## 0. Contratto per qualsiasi LLM

Un harness (Grok, Claude Code, Cursor, Copilot, Codex, Windsurf) è solo un ospite. La repo non contiene skill per-vendor.

| Artefatto | Perché è universale |
| --- | --- |
| `AGENTS.md` | Nome standard che quasi tutti gli agenti caricano in automatico |
| `agent.md` | Conoscenza di dominio (una sola fonte per i numeri U1) |
| `skills/<nome>/SKILL.md` | Procedure Agent Skills (`name` + `description` + body) |
| `python scripts/u1 …` | Tool deterministici, JSON su stdout — funzionano anche **senza MCP** |

MCP (`openscad-mcp`, `agentcad`, `klipper-mcp`) è **opzionale**. Se l’MCP non è connesso, l’agente usa comunque il CLI. Non bloccare un pezzo perché manca un server MCP.

## 1. Livelli (fail-soft)

Il doctor (`python scripts/u1 doctor`) espone tre tier. Il clone è “riuscito” quando il **core** è verde.

| Tier | Serve a | Obbligatorio per clonare? |
| --- | --- | --- |
| **core** — Python 3.12 venv, `u1tools`, OpenSCAD CLI | compile + preview + DfAM + 3MF | Sì |
| **slicing** — Snapmaker Orca (o OrcaSlicer + profilo U1 flattened) | G-code / stime | No (Metodo A = apri in Orca GUI) |
| **printer** — `SNAPMAKER_U1_HOST` raggiungibile :7125 | status / upload | No |

## 2. Software

### 2.1 Sempre (core)

| Componente | Vincolo | Note |
| --- | --- | --- |
| OS | macOS 12+ o Windows 10+, Linux recente | Bootstrap testato su macOS; Windows usa `bootstrap.ps1` + zip portabili |
| `uv` | ultimo stabile | `scripts/bootstrap.sh` lo installa |
| Python | **3.12.x** nel `.venv` | `.python-version`. 3.13+ va per numpy/trimesh; **build123d/OCCT no** (≥3.13). 3.14 di sistema non è il runtime di progetto |
| Pacchetti | `pyproject.toml` extra default | numpy, trimesh, scipy, networkx, lxml, pillow, requests; `manifold3d` se Python &lt; 3.14 |
| OpenSCAD | CLI, 2021.01+ (snapshot 2026 ok) | `bootstrap.py` lo scarica in `~/Applications` (mac) o `%LOCALAPPDATA%\AgentStampanteU1\apps` (win). Override: `OPENSCAD_PATH` |

### 2.2 CAD Python (extra, non il default)

```bash
uv pip install -e ".[cad]"
```

Solo su Python 3.11–3.12. Default di progetto resta OpenSCAD (`agent.md` §5C).

Riferimenti valutati, **non** vendored:

- [agentcad](https://github.com/jdilla1277/agentcad) — CLI JSON + MCP, build123d
- [cad-khana](https://github.com/cyberchitta/cad-khana) — diagnostica interferenze / pareti
- [openscad-mcp](https://github.com/quellant/openscad-mcp) (e fork analoghi) — render/export SCAD

Li usiamo come modello di *feedback loop*, non come dipendenza runtime. Il runtime è `u1tools`.

### 2.3 Slicing (opt-in)

| Componente | Vincolo |
| --- | --- |
| Snapmaker Orca | [download ufficiale](https://www.snapmaker.com/snapmaker-orca); macOS 12+ |
| oppure OrcaSlicer 2.3+ | solo con profilo macchina **Snapmaker U1** |
| CLI | binario `Snapmaker_Orca` / `orca-slicer`; override `ORCA_SLICER_BIN` |
| Profili | **flattened** sotto `profiles/` — quelli con `inherits` in CLI cadono sui default |

Flag CLI **reali** (Orca 2.3/2.4). Non usare `--slice-all-plate` (non esiste):

```text
orca-slicer --slice 0 --load-settings "machine.json;process.json" \
  --load-filaments filament.json --export-3mf out.gcode.3mf model.3mf
```

`--slice 0` = tutti i plate. Stock: [Snapmaker/Orca_Presets](https://github.com/Snapmaker/Orca_Presets). Esperienza headless U1 sul campo: [snapmaker-u1-toolkit](https://github.com/bbolinger/snapmaker-u1-toolkit) (non è una dipendenza; è un precedente di safety).

### 2.4 Stampante (opt-in)

| Variabile | Default | Ruolo |
| --- | --- | --- |
| `SNAPMAKER_U1_HOST` | (vuoto) | IP/hostname LAN |
| `SNAPMAKER_U1_PORT` | `7125` | Moonraker |
| `SNAPMAKER_U1_API_KEY` | (vuoto) | se Moonraker è autenticato |

Copia `.env.example` → `.env`. Wi-Fi **2.4 GHz**. Fluidd è in genere sulla porta 80.

## 3. Bootstrap

```bash
# macOS / Linux
python3 scripts/bootstrap.py
source .venv/bin/activate

# Windows
powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1
.\.venv\Scripts\activate

python scripts/u1 doctor          # deve dare tiers.core_llm_cad_loop = true
python scripts/u1 compile examples/cube.scad -o artifacts/cube.stl
python scripts/u1 handoff artifacts/cube.stl -d artifacts/handoff-cube
```

`--skip-apps` salta i download di OpenSCAD/Orca. `--skip-orca` installa solo OpenSCAD.

Senza OpenSCAD il doctor è rosso: è voluto. Il loop inner non può auto-correggersi. Senza Orca puoi comunque produrre il `.3mf` e aprirlo dopo.

## 4. Cosa l’LLM *non* deve fare (anche con tool a posto)

Elenco normativo in `agent.md` §8. In sintesi: niente G-code a mano, niente STL token-per-token, niente `print=true` all’upload, niente T1 = Toolhead 1, niente Luban.

## 5. MCP (facoltativo)

Se un giorno si aggiunge un `.mcp.json`, resta un *plus* sul CLI. Il CLI è la superficie stabile perché:

- funziona in agenti senza MCP;
- l’output è JSON parseabile;
- i gate (max 4 tool, `print=false`, frase `START PRINT`) stanno nel codice, non nel prompt.

## 6. Verifica “ambiente replicato”

Un clone è ok quando `u1 doctor` riporta:

- `errors: []`
- `knowledge.agent_md: true`
- tutte le chiavi in `knowledge.skills` a `true` (file sotto `skills/`)
- `openscad.ok: true`
- `python.ok_for_core: true`

Orca e host stampante possono restare in `warnings`.
