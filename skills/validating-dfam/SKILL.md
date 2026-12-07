---
name: validating-dfam
description: Use when a mesh exists and you must check watertight/manifold, bounding box vs active printer bed, overhangs, bed contact area, or minimum wall thickness before export. Slash: /validating-dfam
---

# Validating DfAM

Un solido matematicamente chiuso può essere instampabile. `u1 dfam` legge automaticamente i limiti dal profilo stampante attivo (`.u1/profile.json`: `bed_mm`, `safe_bed_mm`, `nozzle_mm`, `min_wall_mm = 2 × nozzle_mm`, `overhang_deg`).

```bash
python scripts/u1 dfam models/<nome>/part.stl
```

Flag opzionali:
- `--allow-full-bed`: usa `bed_mm` nominale invece di `safe_bed_mm` (solo se l'utente accetta margini ridotti per prime tower / brim).
- `--bed X,Y,Z`, `--nozzle 0.6`, `--min-wall 1.2`, `--overhang 45`: override temporanei per singola verifica.

## Come usare il JSON

| Campo / issue | Azione |
| --- | --- |
| `not_watertight` / `bad_winding` / `non_positive_volume` | Errore. Ricompila il CAD. |
| `bbox_exceeds_volume` / `bbox_exceeds_nominal` | Riduci, ruota o dividi il pezzo in più parti. |
| `thin_wall` | Ispessisci la parete (≥ 2 × `nozzle_mm`, es. ≥ 0.8 mm a ugello 0.4). |
| `overhangs` *(warning)* | Riorienta, aggiungi smussi o dichiara supporti. |
| `small_bed_contact` *(warning)* | Crea una faccia piana d'appoggio sul piatto o aggiungi brim. |

`ok: false` → outer loop sul **sorgente**. Il campionamento spessori è deterministico (seed fisso) e filtra le normali opposte per evitare falsi allarmi su spigoli/smussi.
