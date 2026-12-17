---
name: slicing-orca
description: Use when the user asks to slice, flatten slicer profiles, estimate print time/filament, validate G-code safety, or prepare files for Level 1/2 automated printing. Never write G-code by hand. Slash: /slicing-orca
---

# Slicing CLI & G-code Validation (Livello 1 / 2)

Default di progetto (Livello 0): **apri `part.3mf` nello slicer GUI**. Questa skill entra in gioco quando l’utente vuole stime di tempo/materiale o preparare un file `.gcode` pronto per l'upload (Livello 1/2). Verifica prima con `python scripts/u1 route <caso> --need-slice`: se manca lo slicer (~200 MB) o mancano i profili appiattiti, informa l'utente e attendi conferma prima di installare o eseguire `u1 profiles sync`.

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

## Confrontare le varianti dopo lo slicing

Per una sfera decorativa verifica la superficie visibile, l'appoggio e la chiusura della calotta. A parità di diametro, stampante, materiale e finitura, confronta il 5% e il 10% di riempimento. Valuta il guscio allo 0% solo se ogni nuovo strato può appoggiarsi a quello precedente o formare un ponte affidabile. Un'altra prova possibile usa due semisfere cave appoggiate sul bordo. Verifica la giunzione e includi entrambe le metà nel confronto.

Salva le alternative in cartelle distinte. Usa esportazioni complete di un solo piatto per variante. `compare-slices` legge soltanto file già generati dallo slicer, anche `.gcode.3mf`. Esegue i controlli di `check-gcode` sul profilo attivo. Non cambia livelli di autonomia e non invia file.

```bash
python scripts/u1 compare-slices prova5/part.gcode prova10/part.gcode guscio/part.gcode
```

Il primo confronto mostra le stime dello slicer in secondi e grammi. Metti per prima la variante di riferimento. Se i dati sono completi e i controlli superati, `delta_vs_first` indica le differenze rispetto a quella variante. Valori negativi indicano un risparmio. Esamina i percorsi strato per strato, le cicatrici dei supporti e i cambi di colore. Chiedi quali versioni rispettano la qualità desiderata. Se l'utente approva visivamente le prime due, ripeti il confronto indicando quei due file con `--approved`.

```bash
python scripts/u1 compare-slices prova5/part.gcode prova10/part.gcode guscio/part.gcode --approved prova5/part.gcode --approved prova10/part.gcode
```

In `candidates`, leggi le cause di esclusione in `excluded`. Un file con controlli falliti, senza estrusione rilevata o senza entrambe le stime positive è escluso anche se approvato. Se un controllo fallisce, il comando restituisce un codice di errore. Correggi la variante prima di riutilizzarla.

Tra le opzioni ammesse, `frontier` scarta una variante se un'altra è più veloce senza consumare di più oppure più leggera senza impiegare più tempo. Se resta una sola opzione, `recommendation` ne riporta il percorso. In caso di parità o compromesso mostra all'utente le differenze in minuti e grammi senza scegliere al suo posto. Le stime valgono per i file esaminati. Il consenso alla qualità non autorizza l'avvio di una stampa.
