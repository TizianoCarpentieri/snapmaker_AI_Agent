# skills/

Procedure **universali** per qualsiasi LLM (Grok, Claude Code, Cursor, Copilot, Codex, Antigravity, …).
Nessuna copia per-vendor: un solo albero, versionato con la repo.

## Scelta del percorso

| `u1 route` | Skill | CLI | Pack |
| --- | --- | --- | --- |
| `cad`, quote precise | [compiling-cad](compiling-cad/SKILL.md) | `u1 compile` | core + OpenSCAD o `cad` |
| `mesh`, STL/OBJ/3MF | [editing-mesh](editing-mesh/SKILL.md) | `u1 mesh` | core, `mesh-edit` per voxel |
| `photo`, 1 o 3–4 viste (locale / fal) | [image-to-3d](image-to-3d/SKILL.md) | `u1 photo` | `ai3d-local` o `ai3d-cloud` con consenso |
| `photo` / `organic` via Rodin MCP | [rodin-mcp](rodin-mcp/SKILL.md) | `u1 route photo\|organic --engine rodin-mcp` | Hyper3D Rodin MCP (`https://api.hyper3d.com/api/mcp`) o `@hyper3d/cli` |
| `organic`, scultura da testo | [creating-organic](creating-organic/SKILL.md) | `u1 concept` → immagine approvata → `u1 photo --concept` o Rodin MCP | strumento immagini + pack foto / Rodin MCP |

## Procedura comune

| Cartella | Quando leggerla | CLI |
| --- | --- | --- |
| `configuring-printer/` | prima sessione (`.u1/profile.json` assente), cambio stampante/slicer/livello autonomia | `python scripts/u1 discover` / `u1 init` / `u1 profile` |
| `checking-environment/` | clone fresco, doctor rosso, binari mancanti | `python scripts/u1 doctor` |
| `u1-pipeline/` | qualsiasi pezzo stampabile (orchestra le altre) | (end-to-end) |
| `compiling-cad/` | codice SCAD/Python → mesh | `python scripts/u1 compile` |
| `inspecting-geometry/` | preview PNG / vision | `python scripts/u1 preview` |
| `validating-dfam/` | manifold, piatto, sbalzi, appoggio, pareti deterministiche | `python scripts/u1 dfam` |
| `assembling-3mf/` | 3MF Core compliant + `model_settings.config` + handoff multi-parte | `python scripts/u1 assemble` / `u1 handoff` / `u1 open` |
| `publishing-marketplace/` | raccolta dati e pacchetto standardizzato per pubblicazione su marketplace (MakerWorld, Printables, Cults3D, Etsy) | `python scripts/u1 publish-pack` |
| `slicing-orca/` | profili, slicing con override, ottimizzazione slicer-aware (3 varianti) e confronto | `python scripts/u1 profiles` / `u1 slice --set` / `u1 check-gcode` / `u1 compare-slices` |
| `controlling-u1/` | Moonraker U1 e Klipper generico (Livello 1 upload / Livello 2 preflight + start) | `python scripts/u1 printer` |

Le regole universali stanno in `AGENTS.md` (unico file agente in radice) e `docs/KNOWLEDGE.md`; le specifiche macchina in `printers/<id>.md` e `.u1/profile.json`.
Ingresso unico: `python scripts/u1`. JSON su stdout, diagnostica su stderr. Non unire i due stream.
