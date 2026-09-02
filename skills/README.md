# skills/

Procedure **universali** per qualsiasi LLM (Grok, Claude Code, Cursor, Copilot, Codex, …).
Non ci sono copie per vendor: un solo albero, versionato con la repo.

| Cartella | Quando leggerla | CLI |
| --- | --- | --- |
| `checking-environment/` | clone fresco, doctor rosso, binari mancanti | `python scripts/u1 doctor` |
| `u1-pipeline/` | qualsiasi pezzo stampabile | (orchestra le altre) |
| `compiling-cad/` | codice SCAD/Python → mesh | `python scripts/u1 compile` |
| `inspecting-geometry/` | preview PNG / vision | `python scripts/u1 preview` |
| `validating-dfam/` | manifold, piatto, sbalzi, pareti | `python scripts/u1 dfam` |
| `assembling-3mf/` | 3MF + handoff per Orca | `python scripts/u1 assemble` / `u1 handoff` |
| `slicing-orca/` | slicing headless (opt-in) | `python scripts/u1 slice` |
| `controlling-u1/` | Moonraker (opt-in, gated) | `python scripts/u1 printer` |

I **numeri U1** (volume, T0–T3, temperature, fail-closed) stanno solo in `agent.md`.
Le skill dicono *come* chiudere i loop; `agent.md` dice *quali vincoli* valgono.

Ingresso: `python scripts/u1`. JSON su stdout, diagnostica su stderr. Non unire i due stream.
