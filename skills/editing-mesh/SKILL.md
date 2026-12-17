---
name: editing-mesh
description: Ispezionare, riparare, scalare, tagliare o separare mesh STL, OBJ e 3MF su CPU, incluse sculture GLB e assegnazioni di più estrusori.
---

# Modifica riproducibile su CPU

Leggi profilo, `AGENTS.md` e `docs/KNOWLEDGE.md`. `u1 route mesh` mostra lo stato e gli eventuali `missing_actions`. `u1 setup-pack mesh-edit` aggiunge il remesh voxel (chiedi conferma prima di installare). Conserva originale e comandi accanto a ogni versione. Verifica dimensioni dopo l'importazione. STL e OBJ sono interpretati in mm, 3MF con unità e trasformazioni, GLB in metri con Y convertito in Z. Importazione geometrica, senza replicare impostazioni, modificatori o materiali di uno slicer.

```bash
python scripts/u1 mesh inspect originale.3mf
python scripts/u1 mesh repair originale.3mf --height-mm 120 --cut-mm 0.6 -o models/arte/part.stl
python scripts/u1 mesh scale originale.obj --max-mm 160 -o scalato.stl
python scripts/u1 mesh cut scalato.stl --cut-mm 1 -o piano.stl
python scripts/u1 mesh boolean piano.stl base.stl --op union -o unito.stl
python scripts/u1 mesh boolean unito.stl utensile.stl --op difference -o forato.stl
python scripts/u1 mesh boolean forato.stl volume.stl --op intersection -o sezione.stl
python scripts/u1 mesh voxel danneggiato.stl --pitch-mm 0.5 -o ricostruito.stl
```

- `repair` corregge orientamento, duplicati e piccoli fori. `--largest` conserva solo il corpo maggiore e le sue cavità. Verifica i corpi rimossi. `--height-mm` indica l'altezza dopo il taglio. Con `--max-mm` si taglia in mm originali prima di scalare.
- Per basi, scritte a rilievo o fori compila l'operando con [compiling-cad](../compiling-cad/SKILL.md) nello stesso sistema di coordinate. Controlla la compenetrazione per l'unione. Per inserti separati sottrai l'utensile e conserva anche l'inserto.
- `voxel` è un recupero esplicito. Può chiudere cavità, fondere ali e alterare le quote. Confronta prima e dopo. Evita il remesh se il difetto è solo locale.
- `split` separa i corpi già disconnessi nell'ordine di `inspect`. Per dettagli fusi servono booleane o una nuova geometria. Assegna un valore per corpo, ripetibile, entro i limiti del profilo. Sulla U1 usa T0 (Toolhead 1), T1 (Toolhead 2), T2 (Toolhead 3), T3 (Toolhead 4).

```bash
python scripts/u1 mesh split dettagli.stl -d models/ali/parti --tools T0,T1
python scripts/u1 preview models/ali/parti/toolmap.json -d models/ali/preview
python scripts/u1 dfam models/ali/parti/toolmap.json
# Dopo verifica visiva e approvazione
python scripts/u1 handoff models/ali/parti/toolmap.json -d models/ali
```

Risolvi eventuali `overlapping_bodies` prima della consegna. Completa colori e materiali nella mappa, controlla allineamento e pareti per corpo, isole e punti d'appoggio nel percorso a strati. Riduci i cambi di testina quando non aggiungono valore visivo. Per un solo STL usa lo stesso flusso passando `part.stl`.
