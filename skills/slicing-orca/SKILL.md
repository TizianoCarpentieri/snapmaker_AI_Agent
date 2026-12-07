---
name: slicing-orca
description: Use when the user asks to slice, flatten slicer profiles, estimate print time/filament, validate G-code safety, or prepare files for Level 1/2 automated printing. Never write G-code by hand. Slash: /slicing-orca
---

# Slicing CLI & G-code Validation (Livello 1 / 2)

Default di progetto (Livello 0): **apri `part.3mf` nello slicer GUI**. Questa skill entra in gioco quando l’utente vuole stime di tempo/materiale o preparare un file `.gcode` pronto per l'upload (Livello 1/2).

## Passo 1 — Profili flattened automatici (una volta sola)

I JSON di Orca / Snapmaker Orca / Bambu Studio con `"inherits"` falliscono silenziosamente in CLI. Genera i profili appiattiti automaticamente dalla tua installazione locale:

```bash
python scripts/u1 profiles sync
# Oppure ispeziona e appiattisci manualmente:
python scripts/u1 profiles list --filter "Snapmaker U1"
python scripts/u1 profiles flatten path/to/profile.json -o profiles/local/out.json
```

`u1 slice` **rifiuta via codice** qualsiasi profilo JSON che contiene ancora `"inherits"`.

## Passo 2 — Slice + Validazione automatica + Riepilogo umano

```bash
# Usa automaticamente i profili salvati in .u1/profile.json:
python scripts/u1 slice models/<nome>/part.3mf -d models/<nome>/slice

# Oppure multi-filamento esplicito:
python scripts/u1 slice models/<nome>/part.3mf -d models/<nome>/slice \
  --machine profiles/local/.../machine.json \
  --process profiles/local/.../process.json \
  --filament profiles/local/.../pla_black.json \
  --filament profiles/local/.../pla_white.json
```

Cosa fa `u1 slice` in automatico:
1. Verifica che tutti i profili JSON siano flattened (no `inherits`).
2. Esegue lo slicer CLI (`--slice 0`, `--export-3mf`).
3. Estrae il file `.gcode` eseguibile in `models/<nome>/slice/<stem>.gcode` (pronto per `u1 printer upload`).
4. Esegue `u1 check-gcode` verificando: temperature ≤ limiti profilo, assenza `NaN`/`inf`, numero estrusori, bounding box nel piatto, `filament_density > 0`, flavor e macro di avvio richieste (es. `PRINT_START` su U1).
5. Restituisce `summary_it` pronto da mostrare all'utente:
   > *"Tempo stimato: 48 min · Filamento: ~22.4 g PLA · Layer: 0.20 mm · Controlli sicurezza: OK"*

Per validare manualmente un `.gcode` o `.gcode.3mf` esistente:

```bash
python scripts/u1 check-gcode models/<nome>/slice/part.gcode
```

Se la validazione fallisce (`ok: false`): **non modificare mai il G-code a mano**. Correggi i profili/modello e riesegui `u1 slice`, oppure usa la GUI dello slicer.
