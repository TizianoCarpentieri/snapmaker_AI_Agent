---
name: assembling-3mf
description: Use when packing one or more bodies into a 3MF Core compliant package with real #RRGGBB colors, model_settings.config extruder mapping, and slicer-specific handoff instructions. Slash: /assembling-3mf
---

# Assembling 3MF & Handoff

Genera file `.3mf` conformi allo standard **3MF Core** (ID risorsa univoci, colori `#RRGGBB`) arricchiti con `Metadata/model_settings.config` per l'assegnazione automatica degli estrusori in **Snapmaker Orca, OrcaSlicer, Bambu Studio e PrusaSlicer**.

Il numero massimo di filamenti distinti viene letto automaticamente da `.u1/profile.json` (`extruders`: 4 su Snapmaker U1, 1 su stampanti mono-estrusore, ecc.). Più corpi separati possono condividere lo stesso estrusore (es. scatola + coperchio su `T0`).

## Handoff monocolore

```bash
python scripts/u1 handoff models/<nome>/part.stl -d models/<nome> --tool T0 --material PLA --color "#CCCCCC"
```

## Handoff multicolore / multiparte

**Via A — tramite `toolmap.json`:**

```json
{
  "title": "nome-pezzo",
  "objects": [
    {"path": "base.stl", "name": "base", "tool": "T0", "material": "PLA", "color": "#111111"},
    {"path": "logo.stl", "name": "logo", "tool": "T1", "material": "PLA", "color": "#F2F2F2"}
  ]
}
```

```bash
python scripts/u1 handoff models/<nome>/toolmap.json -d models/<nome>
```

**Via B — direttamente da CLI con `--part`:**

```bash
python scripts/u1 handoff -d models/<nome> \
  --part models/<nome>/base.stl:T0:PLA:#111111 \
  --part models/<nome>/logo.stl:T1:PLA:#F2F2F2
```

**Solo assemble (senza card di istruzioni):**

```bash
python scripts/u1 assemble models/<nome>/toolmap.json -o models/<nome>/part.3mf
```

## Dopo l'handoff

- Viene generata la card personalizzata per lo slicer attivo (`APRI_IN_ORCA.md`, `APRI_IN_PRUSASLICER.md`, `APRI_IN_BAMBU_STUDIO.md`, ecc.) con tabella parti/estrusori/materiali.
- Per aprire subito lo slicer sul PC locale: `python scripts/u1 open models/<nome>/part.3mf`.
- Mappa testine: ricordare sempre che `T0` = Toolhead 1 / Estrusore 1 (mai `T1 = Toolhead 1`).
