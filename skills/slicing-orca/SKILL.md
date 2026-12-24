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

## Passo 2 — Slice + Validazione automatica + Override per varianti

```bash
# Usa automaticamente i profili salvati in .u1/profile.json:
python scripts/u1 slice models/<nome>/part.3mf -d models/<nome>/slice

# Con override puliti per una variante (non modifica i profili in profiles/local/):
python scripts/u1 slice models/<nome>/part.3mf -d models/<nome>/slice_safe \
  --set layer_height=0.16 --set wall_loops=3 --set sparse_infill_density=10% \
  --set enable_support=1 --set support_type=tree(auto) --set support_style=organic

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

## Ottimizzazione Slicer-Aware (Docs-first) e Proposta di 3 Varianti

Dopo l'approvazione visiva del modello `.3mf` / `.stl`, **prima di chiudere la consegna**:

1. **Identifica lo slicer reale dell'utente** (es. Snapmaker Orca, OrcaSlicer, Bambu Studio, PrusaSlicer, Cura) con versione, diametro ugello e materiale (leggendo `.u1/profile.json` o chiedendo con una domanda diretta).
2. **Consulta sempre la documentazione ufficiale** (e i profili reali del sistema) per quello specifico slicer prima di citare nomi di parametri, tipi di supporto, valori di cucitura o flag CLI. Non inventare mai nomi di impostazioni.
3. **Proponi sempre 3 versioni concrete a confronto** su **tempi**, **sicurezza/affidabilità del risultato** e **grammi di materiale**:
   - **Variante 1 — Massima Sicurezza & Dettaglio:** layer fine (es. `0,12–0,16 mm`), `3` pareti, supporti completi conservativi (`organic` / `25°` / `wall_count=1` / `critici=OFF` su Orca), brim se l'appoggio è ridotto, cucitura sul retro. Massima affidabilità estetica e meccanica.
   - **Variante 2 — Bilanciata *(Consigliata)*:** layer intermedio (es. `0,16 mm` o variabile), `2–3` pareti, riempimento efficiente (`8–10%` gyroid/lightning su pezzi decorativi), supporti puliti (`tree_slim` dove sicuri). Miglior equilibrio tra tempo, grammi e qualità.
   - **Variante 3 — Rapida & Risparmio Materiale:** layer più veloce (es. `0,20 mm`), `2` pareti, riempimento ridotto (`5%` o strategia leggera solo dopo verifica di tenuta dei tetti/sbalzi), supporti essenziali sicuri. Minimo consumo e tempo senza compromettere la riuscita.
4. **Con CLI disponibile (`tiers.slicing = true`):** genera davvero tutte e 3 le varianti in cartelle distinte tramite `u1 slice ... --set KEY=VALUE` (o `--process-overrides`), validale tutte con `u1 check-gcode` e confronta tempi e grammi reali con `u1 compare-slices`:
   ```bash
   python scripts/u1 slice models/<nome>/part.3mf -d models/<nome>/v1_sicura --set layer_height=0.16 --set wall_loops=3 --set sparse_infill_density=10%
   python scripts/u1 slice models/<nome>/part.3mf -d models/<nome>/v2_bilanciata --set layer_height=0.16 --set wall_loops=2 --set sparse_infill_density=8%
   python scripts/u1 slice models/<nome>/part.3mf -d models/<nome>/v3_rapida --set layer_height=0.20 --set wall_loops=2 --set sparse_infill_density=5%
   python scripts/u1 compare-slices models/<nome>/v1_sicura/*.gcode models/<nome>/v2_bilanciata/*.gcode models/<nome>/v3_rapida/*.gcode
   ```
5. **Solo GUI (Livello 0 o slicer senza CLI, es. Cura):** consegna `part.3mf` + una tabella chiara con le **3 varianti** usando i nomi esatti dei parametri della documentazione ufficiale dello slicer scelto dall'utente, così possa scegliere in 10 secondi in base a priorità di tempo, sicurezza o grammi.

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

## Progetti `.3mf` nativi e verifica su Snapmaker Orca 2.4.2

- **Stessa versione slicer tra PC:** i `.3mf` salvati da OrcaSlicer upstream (`BambuStudio-2.3.x`) usano nomi preset diversi (`0.16 Optimal`, `Generic PLA`), `nozzle_type: hardened_steel` e un generatore `tree_slim` diverso da Snapmaker Orca `2.4.2`; il dialogo *"Trasferisci"* trasferisce solo le chiavi in `different_settings_to_system`. Per cifre identiche al minuto/grammo fra due PC, esporta nativamente con `snapmaker-orca --export-3mf out.3mf in.3mf` (o da GUI 2.4.2) usando `Snapmaker U1 (0.4 nozzle)` (`stainless_steel`), `0.16mm/0.20mm Standard @Snapmaker U1 (0.4 nozzle)` e i 4 slot `Generic PLA @U1 0.4 nozzle`, omettendo `compatible_prints` da `project_settings.config`.
- **Profili BOM UTF-8:** i profili ufficiali di Snapmaker Orca 2.4.2 contengono BOM UTF-8; `u1 profiles sync` li legge in `utf-8-sig` evitando il fallback silenzioso su profili di altre stampanti.
- **Cucitura dipinta e supporti sculture:** controlla sempre `paint_seam` dentro `3D/Objects/*.model` oltre a `seam_position`. Su sculture organiche a `0,16 mm`, evita `tree_support_wall_count = 0` (tronchi a 2 pareti troppo pesanti) e `30° + support_critical_regions_only = 1` (lascia isole sospese); usa `tree_support_wall_count = 1`, `support_threshold_angle = 25°`, `support_critical_regions_only = 0`, `support_top_z_distance = 0,18 mm`, `support_interface_spacing = 0,2 mm` (`organic` per sbalzi più puliti e ~0 isole, `tree_slim` per risparmiare ~40 min).
- **PLA su PEI 65 °C:** l'avviso `1000C001` (`bed_temperature_too_high_than_filament`) è normale con `Generic PLA @U1 0.4 nozzle`; su stampe lunghe tenere porta/top cover aperti.
