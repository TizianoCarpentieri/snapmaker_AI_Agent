---
name: slicing-orca
description: Use when the user asks to slice, estimate print time/filament, produce U1 G-code, or run Orca/Snapmaker Orca CLI. Not for writing G-code by hand. Slash: /slicing-orca
---

# Slicing Orca (Metodo B, opt-in)

Default di progetto: **apri il 3MF in Snapmaker Orca**. Questo skill esiste solo se l’utente chiede stima o G-code, e `u1 doctor` vede Orca.

Non esiste il flag `--slice-all-plate`. CLI reale (Orca 2.3/2.4):

```bash
python scripts/u1 slice models/<nome>/part.3mf -d models/<nome>/slice \
  --machine profiles/.../machine.json \
  --process profiles/.../process.json \
  --filament profiles/.../filament.json
```

`--slice 0` = tutti i plate (già il default del wrapper). Profili **flattened**: quelli con `inherits` in CLI cadono sui default (`agent.md` §9).

## Dopo lo slice

Leggi l’header G-code. Deve quadrare:

- `printer_settings_id` Snapmaker U1
- flavor Klipper, start macro tipo `PRINT_START` (non un `G28` nudo)
- T ugello ≤ 300 °C, letto ≤ 100 °C
- ≤ 4 filamenti, primo `Tn` in T0–T3
- niente `X-nan`

Fallisce? Non “correggere” il G-code a mano. Riconta i profili o torna al 3MF.

Luban / Cura / profili Bambu così come sono: vietati (`agent.md` §8).
