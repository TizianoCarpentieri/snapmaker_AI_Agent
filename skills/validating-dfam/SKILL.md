---
name: validating-dfam
description: Use when a mesh exists and you must check watertight/manifold, bounding box vs U1 bed, overhangs, or minimum wall thickness before export. Slash: /validating-dfam
---

# Validating DfAM

Un solido matematicamente chiuso può essere instampabile. I limiti numerici sono in `agent.md` §3 e §7; questo tool li misura.

```bash
python scripts/u1 dfam models/<nome>/part.stl
```

`--allow-full-bed` solo se l’utente chiede esplicitamente i 270³ mm (e accetta il rischio prime tower / travel limit).

## Come usare il JSON

| Campo / issue | Azione |
| --- | --- |
| `not_watertight` / `bad_winding` / `non_positive_volume` | Errore. Ricompila il CAD. |
| `bbox_exceeds_*` | Riduci o spezza il pezzo. |
| `thin_wall` | Ispessisci (≥ 0.8 mm a ugello 0.4). |
| `overhangs` (warning) | Riorienta, cangia, o dichiara supporti (anche T3 materiale diverso). |

`ok: false` → outer loop sul **sorgente**. Non “riparare” la mesh con un editor STL a occhio.

Lo spessore minimo è campionato (raggi): è un segnale, non un FEM. Se `min_wall_mm` è null, non inventare un valore.
