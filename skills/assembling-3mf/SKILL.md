---
name: assembling-3mf
description: Use when packing one or more bodies into a 3MF with T0–T3 toolhead assignment, multi-color or multi-material U1 jobs, or a toolmap.json. Slash: /assembling-3mf
---

# Assembling 3MF (toolchanger)

La U1 ha 4 ugelli, non un AMS. Un corpo per materiale/colore, max 4 per plate. Mapping umano ≠ Klipper: vedi `agent.md` §4.

## Toolmap

```json
{
  "title": "nome-pezzo",
  "objects": [
    {"path": "models/nome/base.stl", "name": "base", "tool": "T0", "material": "PLA", "color": "#111111"},
    {"path": "models/nome/logo.stl", "name": "logo", "tool": "T1", "material": "PLA", "color": "#f2f2f2"}
  ]
}
```

```bash
python scripts/u1 assemble models/<nome>/toolmap.json -o models/<nome>/part.3mf
```

Un solo materiale: usa comunque `python scripts/u1 handoff …stl -d models/<nome>` così l’utente ha **sempre** un `part.3mf` da importare in Orca.

## Dopo l’assemble

- Nomi oggetto `T0_…`. Orca può comunque richiedere l’assegnazione estrusore in GUI: dillo all’utente.
- Sidecar `part.toolmap.json` = verità del mapping. Non perdere T0 ≠ Toolhead 1.
- 3MF di Bambu/Prusa/MakerWorld: non “aprire e sperare” (`agent.md` §5).
