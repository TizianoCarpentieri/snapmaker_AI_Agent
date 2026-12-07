# skills/

Procedure **universali** per qualsiasi LLM (Grok, Claude Code, Cursor, Copilot, Codex, Antigravity, …).
Nessuna copia per-vendor: un solo albero, versionato con la repo.

| Cartella | Quando leggerla | CLI |
| --- | --- | --- |
| `configuring-printer/` | prima sessione (`.u1/profile.json` assente), cambio stampante/slicer/livello autonomia | `python scripts/u1 discover` / `u1 init` / `u1 profile` |
| `checking-environment/` | clone fresco, doctor rosso, binari mancanti | `python scripts/u1 doctor` |
| `u1-pipeline/` | qualsiasi pezzo stampabile (orchestra le altre) | (end-to-end) |
| `compiling-cad/` | codice SCAD/Python → mesh | `python scripts/u1 compile` |
| `inspecting-geometry/` | preview PNG / vision | `python scripts/u1 preview` |
| `validating-dfam/` | manifold, piatto, sbalzi, appoggio, pareti deterministiche | `python scripts/u1 dfam` |
| `assembling-3mf/` | 3MF Core compliant + `model_settings.config` + handoff multi-parte | `python scripts/u1 assemble` / `u1 handoff` / `u1 open` |
| `slicing-orca/` | auto-flatten profili, slicing CLI validato + riepilogo umano | `python scripts/u1 profiles` / `u1 slice` / `u1 check-gcode` |
| `controlling-u1/` | Moonraker U1 e Klipper generico (Livello 1 upload / Livello 2 preflight + start) | `python scripts/u1 printer` |

Le regole universali stanno in `agent.md`; le specifiche macchina in `printers/<id>.md` e `.u1/profile.json`.
Ingresso unico: `python scripts/u1`. JSON su stdout, diagnostica su stderr. Non unire i due stream.
