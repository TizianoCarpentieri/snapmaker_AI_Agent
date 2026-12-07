# Requirements — Ambiente Replicabile + Toolchain Universale

Obiettivo: da un clone fresco su **Windows, macOS o Linux**, un utente (anche non tecnico) e un LLM devono poter passare dall'idea alla stampa 3D in sicurezza senza indovinare path, flag o limiti macchina.

---

## 0. Contratto Harness-Agnostico

Nessuna cartella per-vendor (`.claude/`, `.cursor/`, `.grok/`):

| Artefatto | Ruolo |
| --- | --- |
| `AGENTS.md` | Puntatore universale caricato dagli agenti |
| `agent.md` + `printers/<id>.md` | Conoscenza universale + scheda hardware della stampante attiva |
| `.u1/profile.json` *(locale, gitignored)* | Profilo stampante attivo (volume, ugello, estrusori, slicer, backend, autonomia 0/1/2) |
| `skills/<nome>/SKILL.md` | 9 procedure Agent Skills standard |
| `python scripts/u1 …` | CLI deterministico JSON (funziona anche senza MCP) |

---

## 1. Tier di Prontezza (`u1 doctor`)

| Tier | Requisiti | Obbligatorio al clone? |
| --- | --- | --- |
| **core_llm_cad_loop** | Python 3.12 `.venv`, dipendenze `u1tools`, OpenSCAD CLI | Sì |
| **slicer_gui** | Almeno uno slicer rilevato (Snapmaker Orca / OrcaSlicer / Bambu Studio / PrusaSlicer / Cura) | No (puoi comunque esportare `.3mf` e spostarlo) |
| **slicing** | Slicer CLI (Orca / Snapmaker Orca / Bambu) **+** profili JSON **flattened** pronti (`u1 profiles sync`) | Solo per Livello 1 / 2 |
| **printer** | Backend `moonraker-u1` o `moonraker-generic` + host configurato | Solo per Livello 1 / 2 |

---

## 2. Software e Bootstrap

I wrapper `scripts/bootstrap.ps1` (Windows) e `scripts/bootstrap.sh` (macOS/Linux):
1. Installano `uv` se mancante (non richiedono Python di sistema né incappano nello stub Microsoft Store su Windows).
2. Lanciano `uv run --no-project --python 3.12 scripts/bootstrap.py`.
3. Creano `.venv` su **Python 3.12** (compatibile con `build123d`/OCCT + `manifold3d`) e installano `-e ".[cad,dev]"`.
4. Installano **OpenSCAD** risolvendo dinamicamente l'ultimo snapshot con fallback alla release stabile `2021.01`.
5. **Rilevano** tutti gli slicer già presenti sul sistema senza scaricare 200 MB a vuoto (usa `--install-slicer snapmaker-orca` o `--install-slicer orcaslicer` per installarne uno).
6. Scrivono `.env` correttamente (scommentando e aggiornando le chiavi esistenti).
7. `.vscode/settings.json` usa `python.venvPath` cross-platform così VS Code aggancia `.venv` sia su Windows sia su macOS/Linux.

---

## 3. Variabili d'Ambiente (`.env`)

Tutti i parametri principali possono vivere in `.u1/profile.json` (gestito da `u1 init` e `u1 profile set`). Le variabili `.env` restano supportate come override o credenziali:

| Variabile | Alias legacy U1 | Ruolo |
| --- | --- | --- |
| `PRINTER_HOST` | `SNAPMAKER_U1_HOST` | IP o hostname Moonraker |
| `PRINTER_PORT` | `SNAPMAKER_U1_PORT` | Porta Moonraker (default `7125`; vuota non causa crash) |
| `PRINTER_API_KEY` | `SNAPMAKER_U1_API_KEY` | API key Moonraker opzionale |
| `PRINTER_CAMERA_URL` | — | URL snapshot camera fresco |
| `OPENSCAD_PATH` | — | Override binario OpenSCAD |
| `SLICER_BIN` | `ORCA_SLICER_BIN` | Override binario slicer |
| `U1_ORCA_MACHINE` / `PROCESS` / `FILAMENT` | — | Profili flattened per `u1 slice` |
