---
name: validating-dfam
description: Use when a mesh exists and you must check watertight/manifold, bounding box vs active printer bed, overhangs, bed contact area, or minimum wall thickness before export. Slash: /validating-dfam
---

# Validating DfAM

Un solido matematicamente chiuso può essere instampabile. `u1 dfam` legge automaticamente i limiti dal profilo stampante attivo (`.u1/profile.json`: `bed_mm`, `safe_bed_mm`, `nozzle_mm`, `min_wall_mm = 2 × nozzle_mm`, `overhang_deg`).

```bash
python scripts/u1 dfam models/<nome>/part.stl
python scripts/u1 dfam models/<nome>/toolmap.json
```

Per pezzi multicolore, verifica la stessa mappa passata a `preview` e `handoff`. Il controllo usa l'ingombro dell'intero assieme e misura le pareti separatamente per ogni voce in `bodies`. Così un'ala piccola ha lo stesso numero di campioni di un corpo grande. Le superfici di giunzione possono risultare come sbalzi. Controlla che i corpi siano allineati e privi di sovrapposizioni nello slicer. Una mesh unica con parti staccate va prima ispezionata con `mesh inspect` e, se necessario, separata con `mesh split`.

Flag opzionali:
- `--allow-full-bed`: usa `bed_mm` nominale invece di `safe_bed_mm` (solo se l'utente accetta margini ridotti per prime tower / brim).
- `--bed X,Y,Z`, `--nozzle 0.6`, `--min-wall 1.2`, `--overhang 45`: override temporanei per singola verifica.

## Come usare il JSON

| Campo / issue | Azione |
| --- | --- |
| `not_watertight` / `bad_winding` / `non_positive_volume` | Errore. Correggi il CAD o ripara la mesh. |
| `bbox_exceeds_volume` / `bbox_exceeds_nominal` | Riduci, ruota o dividi il pezzo in più parti. |
| `thin_wall` | Ispessisci la parete (≥ 2 × `nozzle_mm`, es. ≥ 0.8 mm a ugello 0.4). |
| `wall_unmeasured` *(warning)* | Nessuna misura affidabile. Ispeziona sezioni e percorsi nello slicer e correggi i dettagli a rischio. |
| `invalid_tool` | Assegna ogni corpo a una testina disponibile sul profilo attivo. |
| `overhangs` *(warning)* | Riorienta, aggiungi smussi o dichiara supporti. |
| `small_bed_contact` *(warning)* | Contano solo i triangoli complanari al fondo. Per una sfera crea un appoggio piano o dividi il modello. Valuta il brim se una superficie piana esiste già. |

`ok: false` → outer loop sul **sorgente**. Il campionamento spessori è deterministico (seed fisso) e filtra le normali opposte per evitare falsi allarmi su spigoli/smussi.

## Qualità e risparmio per oggetti decorativi

Usa `decorative_strategy` solo per prove su oggetti senza carichi strutturali. I suggerimenti dipendono da ugello, parete minima e sbalzi. Nessun parametro dello slicer o della geometria viene cambiato. Il volume geometrico non misura i grammi di filamento.

1. Verifica prima le zone visibili. Metti la cucitura sul retro, usa strati fini sulle curve e più alti nei tratti rettilinei se il preset lo consente. Valuta l'orientamento prima di aggiungere supporti. Per dita, corde o ali ispeziona gli strati anche dopo un esito positivo del campionamento.
2. Confronta a parità di superficie le prove con riempimento al 5% e al 10%. Prova lo 0% solo dopo aver verificato ponti e chiusure. Per una sfera valuta due semisfere cave appoggiate sul bordo. Verifica la calotta e la giunzione. Evita supporti interni irraggiungibili.
3. Scarta le soluzioni che perdono dettaglio o creano strati sospesi. Confronta tempo, grammi, supporti, cambi e spurghi indicati dallo slicer. Al livello 0 il confronto avviene nello slicer dell'utente. Ai livelli superiori usa i profili autorizzati con `u1 slice` e `u1 check-gcode`.
