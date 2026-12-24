# Piano di miglioramento delle pipeline 3D

**Branch `feature/artwork-pipeline` · Windows, RTX 3090 da 24 GB, Snapmaker U1 · 23 dicembre 2026**

Il criterio è riconoscere **quel volto**, riprodurre **quella dentatura** e lasciare intatte le zone che nessuno ha chiesto di modificare. Un buon risultato estetico non compensa un errore d'identità. Se una parte resta invisibile o una quota è incerta, il rapporto lo deve dire.

| Voglio… | Da dove parto | Che cosa ottengo |
| --- | --- | --- |
| Provare subito il PC | [Prima sessione](#prima-sessione) | Controlli sui due 3MF, prova CAD e una generazione locale opzionale |
| Migliorare la fedeltà | [Sviluppo](#sviluppo) | Ordine di implementazione, prove e condizioni di arresto |
| Scegliere il percorso per un lavoro | [Tre percorsi](#tre-percorsi) | Decisioni per descrizioni, immagini e file 3D |
| Decidere se il pezzo è riuscito | [Collaudo](#collaudo) | Criteri di accettazione e scheda da compilare |

**Stato.** Questo piano aggiunge documentazione e traccia l'avanzamento sul branch `feature/artwork-pipeline`:
- **Prima sessione completata (23 dicembre 2026, RTX 3090, partenza `fc7b58a`):** ambiente, `u1 doctor`/`route`, i due 3MF Rodin (`min_wall_mm = 0,590` e `0,329 mm`) e la calotta CAD (`1,599 mm`, appoggio `393,98 mm²`, cavità conservata) sono confermati. La prova GPU `Pixal3D 1536` sul solo fronte (`221,9 s`) ha esposto un crash in `split_bodies` (micro-cubetti voxel e micro-cavità negative post-`solidify`/QEM), la discrepanza `raw_cutout.png` vs `cutout.png` e perdite di fedeltà (2/5 farfalle perse, retro/chignon allucinati, `thin_wall = 0,171 mm` a `Z = 0,956 mm`). I bug strutturali di `mesh.py`/`photo.py` sono stati risolti, testati e verificati end-to-end sul solo post-processing CPU di `raw.glb` (`199,77 cm³`, `bed_contact_area_mm2 = 1.673,76 mm²`, `0` shell negative, `bodies/toolmap.json`, 7 viste e `dfam.json`); il raccordo/corona sottile alla base di `solidify_hollow` resta punto aperto separato. Diario completo in [PIANO_DONNA_NERA_ORO.md](../models/donna_nera_oro/PIANO_DONNA_NERA_ORO.md#diario-di-collaudo--prima-sessione-del-piano-di-miglioramento-2026-12-23-rtx-3090-fc7b58a).
- **P0 completato e verificato (23 dicembre 2026):** realizzato il valutatore 2D/3D oggettivo in [src/u1tools/eval3d.py](../src/u1tools/eval3d.py) (`python scripts/u1 eval benchmark|compare`, senza nuove dipendenze in `.venv`, lasciando intatto `preview.py`) con rasterizzatore pinhole CPU a interpolazione prospettica `1/z` e near-clipping, schema manifest camere compatibile `P1` (`c2w` Blender/NeRF, intrinseche + `hfov_rad`, `crop_box`, `world_up_transform`, `split: used|holdout`), distanze 2D contorni/landmark/curve normalizzate per altezza soggetto e viso (separando visibili/occluse e `used`/`holdout`), distanze 3D bidirezionali su campionamento uniforme di superficie con una sola trasformazione globale (`max_is_sampled: true`), rilevazione automatica di regioni ambigue non osservate, ruota CAD asimmetrica parametrica ([examples/asymmetric_gear.py](../examples/asymmetric_gear.py)) e suite [tests/test_eval3d.py](../tests/test_eval3d.py).
- **P1-A completato e verificato offline (23 dicembre 2026):** realizzato il layer geometrico camera-aware ([src/u1tools/cameras.py](../src/u1tools/cameras.py): rettifica distorsione, padding a quadrato senza stiramento 4/3 con ricalcolo intrinseche/FoV, normalizzazione canonica + `world_up_transform`, rig turnaround e stima elevazione da ellisse base, formato 1:1 tra `eval3d.py` e `transforms.json`), il **Multi-View Consistency Check** a 4 livelli ([src/u1tools/mv_consistency.py](../src/u1tools/mv_consistency.py), CLI `u1 mv-check`: Visual Hull leave-one-out + epipolare interno + rilevamento mirroring interno su viste opposte incrociato con viste ortogonali + ordine profondità/occlusione + mappe di conflitto + 3 policy tra cui `propose_2d_fix` con silhouette/depth/normal/clay/RGB/inpaint mask), il rilevamento `ai3d_local_pixal3d_mv` / `camera_estimator_mapanything` in `doctor`/`route` e la suite [tests/test_cameras_and_consistency.py](../tests/test_cameras_and_consistency.py).
- **P1-B completato e gate sintetico P0 superato su RTX 3090 (23 dicembre 2026):** runtime PyTorch isolato su `D:\u1_ai3d_cache\venv-ai3d-mv` (Python 3.12, PyTorch `2.10.0+cu130`, `triton-windows 3.6.0`, **tutte e 4 le estensioni CUDA `FlexGEMM`, `CuMesh`, `o-voxel` e `NATTEN 0.21.6` compilate da sorgenti ufficiali SM 86** su MSVC 2022 + CUDA 13.5, zero wheel community, `C:` invariato a `55,5 GB` liberi) con pesi `Pixal3D MV` shape-only (`17,55 GB`, MIT), `DINOv3` (`1,21 GB`) e `MapAnything Apache` (`4,91 GB`, Apache 2.0), lasciando intatto `trellis-cli.exe`. Implementati [src/u1tools/pixal3d_mv_worker.py](../src/u1tools/pixal3d_mv_worker.py) (proiezione sparsa diretta sui soli `coords` attivi, fusione pesata da `confidence_mask`, carving visual-hull conservativo confidence-aware sullo Stage 1, remesh GPU `CuMesh` + `manifold3d`) e [src/u1tools/pixal3d_mv.py](../src/u1tools/pixal3d_mv.py) (`u1 mv-reconstruct` e `u1 photo --engine pixal3d-mv`, matting `BiRefNet` locale a framing 1:1 esatto senza crop distruttivo, modalità ibrida turntable `--estimate-cameras --azimuths`). **Gate sintetico P0 (`seed=42`, 4 viste `used` + 2 `holdout`):**
  - `asymmetric_gear` (`1024 → 1536`): VRAM **`4,62 → 9,08 GiB`** allocati (tagliati del 61% rispetto ai `23,18 GiB` upstream a `1536`), `watertight: true`, `align=none` IoU `used` **`0,9750 → 0,9821`** / `holdout` **`0,9738 → 0,9818`**, scarto 3D mediano `0,071 → 0,075 mm` (`Sim(3)`: **`0,062 → 0,044 mm`**, p95 **`0,335 mm`**, IoU `0,9923` / `0,9911`);
  - `synthetic_sculpture` (`1024 → 1536`): VRAM **`4,57 → 5,86 GiB`** allocati (`-75%` a `1536`), il carving Stage 1 elimina lastra di fondo e seconda orecchia simmetrica portando `align=none` IoU `used` da `0,63` a **`0,9740 → 0,9742`**, `holdout` **`0,9734 → 0,9700`**, mediana 3D **`0,320 → 0,267 mm`**, p95 **`1,42 → 1,94 mm`**, landmark visibili **`0,0 px`**;
  - `MapAnything Apache`: validato su RTX 3090 (`1,15–1,50 s`, `7,6–7,8 GiB` VRAM, FoV reale `35,0°–35,9°` `±0,5°` su `donna_nera_oro/input_orig/`), ma su turntable a sfondo statico schiaccia le estrinseche vicino a `0°` → aggiunto warning automatico `ESTIMATED_POSES_COLLAPSED` e modalità ibrida `--estimate-cameras --azimuths`.
- **Collaudo su turnaround reale con incoerenze intenzionali + svolta P1 → P2 (`Direct3D-V3 1536` + fusione retro) completato (23 dicembre 2026):** report completo con tutte le 4 tavole visive in [docs/ESITO_P1_P2_RTX3090.md](ESITO_P1_P2_RTX3090.md). Su un turnaround a 4 viste con gambe specchiate su `right` e corpo spostato + mano staccata su `back`, `u1 mv-check` ha rilevato entrambe le incoerenze (esteso con mascheramento regionale per bande e protezione `front` su shift X), `Pixal3D MV 1536` con maschere regionali (`5,42 GiB` VRAM) ha risolto posa, mani e occlusione gambe (`front IoU = 0,913`, `p95 = 9,5 px`, `bottom` piatto) ma ha perso l'identità `1:1` del volto (`~5 × 5` patch DINOv3 sul viso + media cieca tra viste). L'aggiunta dello stadio **P2 `u1 mv-reconstruct --refine direct3d`** (`Direct3D-V3 1536 --coarse-mesh` + `fuse-p2`: rimozione delle 5 micro-sacche interne negative di Marching Cubes + fusione direzionale del retro occluso su base P1 via `cuBVH` + QEM GPU `CuMesh` + `manifold3d`) ha recuperato `1:1` l'identità del volto rispetto a Rodin conservando capelli/tasche posteriori, posa 4-viste corretta e chiusura `watertight: true` (`810.984` tris, appoggio `4.755 mm²`). Restano aperti: `min_wall = 0,153 mm` raw su orecchino/frange, sporgenza pollice sopra la corda, rocce piramidali ereditate dal coarse e stampa fisica.
- **Benchmark VLM → 3D (24 dicembre 2026, [docs/ESITO_BENCHMARK_VLM_3D.md](ESITO_BENCHMARK_VLM_3D.md)):** validata la triangolazione DLT da VLM nativo dell'harness (`0,218 mm` errore 3D mediano su 150 mm) e confrontate 5 varianti su `test_swing` con slicing reale Snapmaker Orca 2.4.2 (corretto bug crash `--export-3mf` in `src/u1tools/slice.py`). Verdetto visivo onesto: `Rodin Raw` resta superiore sul volto scultoreo 3D e sulle rocce organiche; `VLM-Blueprint` produce parti strutturali e `.3mf` 4-testine U1 pulitissimi; scartati definitivamente il warping `RBF` cieco sui volti (`Strada 2`) e l'ispessimento cieco per normale su micro-solchi.
- **Collaudo tuning locale avanzato su `donna_nera_oro` + `test_swing` (24 dicembre 2026, [docs/ESITO_TUNING_LOCALE_RTX3090.md](ESITO_TUNING_LOCALE_RTX3090.md)):**
  - Su **`donna_nera_oro`** (4 foto reali smartphone): normalizzazione framing VLM (`1600×1600`, IoU visual-hull fronte `0,619 → 0,744`) + filtro notch FFT sulla sola pelle + `P1 (Pixal3D MV 1536, 20 step)` → `P2 (Direct3D-V3 1536, cfg=2,8, 22 step)` (`D3`) elimina le righe FDM rendendo accettabile la **sola vista frontale** (watertight, `1.826,4 mm²` appoggio, slicing Snapmaker Orca 2.4.2 `4 h 25 min`, `105,3 g`, `Z: 0,20→150,05 mm`). **Verdetto visivo utente:** i **lati destro e sinistro sono completamente sbagliati rispetto all'originale** (oltre a micro-ruvidità sul retro/chignon e punte ali a `0,093 mm`).
  - Su **`test_swing`**: maschere VLM v4 su mani/gambe/retro (`S1`, `24` step `cfg=5,5`, `front IoU = 0,9033`) + `P2` calibrato (`S2`, `cfg=3,0`, `18` step, Orca `2 h 17 min`, `42,7 g`) migliorano inclinazione corde/dondolio e profilo laterale; `S3` (senza coarse) riesce meglio su mani/polsi ma perde il dondolio (`left IoU = 0,319`, luna a ciambella); le rocce sotto l'altalena restano scadenti in entrambe; `S4a` (ROI Direct3D senza coarse) collassa in piastrella 2D, mentre `S4b` (`Pixal3D 1536` ROI) arricchisce i volumi facciali ma sdoppia le corde. **Verdetto visivo utente:** miglioramento complessivo di circa **mezzo voto** rispetto al ciclo precedente, ancora lontano da un risultato decente rispetto a Rodin.
- **Prossimo passo:** stampa fisica su Snapmaker U1 (test dettaglio + pezzo completo) e, opzionalmente, valutare integrazione opt-in Rodin MCP (con consenso per job) + eventuale sperimentazione `Crop & Graft` da `S4b` o motori normal-bridged (`Hi3DGen` MIT). Il pull del piano non installa nuovi modelli.

## Prima sessione

### Istruzione da incollare nell'agente del PC potente

> Leggi AGENTS.md, PROJECT_INDEX.md, docs/KNOWLEDGE.md e docs/PIANO_MIGLIORIE_3D.md. Segui la prima sessione del piano. Controlla il PC e il profilo attivo, verifica i due 3MF già nel branch e prova la calotta CAD se build123d è disponibile. Se Pixal3D locale è pronto, esegui il controllo a una vista del paragrafo 4. È un esperimento dichiarato sul fronte. Conserva le quattro foto come riferimento vincolante per la replica. Mostrami le sette viste, gli errori di stampa e le differenze osservabili rispetto agli originali. Distingui sempre eseguito, bloccato e da sviluppare. Non installare o scaricare nulla senza il mio consenso, non inviare immagini al cloud, non modificare l'autonomia e non avviare stampe. Non usare Graphify o subagenti.

### 1. Controllare il PC e preparare i percorsi

I blocchi PowerShell di questa sezione vanno eseguiti **nella stessa sessione, dalla radice del repository**. Se il branch è già attivo, aggiornalo con `git pull --ff-only`. Se Git segnala conflitti o modifiche incompatibili, conserva il lavoro locale. Verifica prima di cambiare branch. Se manca `.venv`, segui la procedura con consenso in [AGENTS.md](../AGENTS.md).

```powershell
git branch --show-current
git rev-parse --short HEAD
python scripts/u1 doctor
python scripts/u1 route mesh
python scripts/u1 route cad
python scripts/u1 route photo --engine pixal3d --views 1

$caso = "models/donna_nera_oro"
$foto = "$caso/input_orig/scultura_donna_nera_oro_v1.jpg"
$modelloA = "$caso/rodin_orig_mcp/part.3mf"
$modelloB = "$caso/rodin_mv/part.3mf"
$run = "$caso/run_prova_$(Get-Date -Format yyyyMMdd_HHmmss)"
foreach ($file in @($foto, $modelloA, $modelloB)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Manca il file $file" }
}
```

Controlla il profilo **Snapmaker U1, ugello 0,4 mm** per confrontare i valori di questo documento. Con una macchina diversa conserva il suo profilo e riporta le soglie effettive. Se manca il profilo, usa `python scripts/u1 discover` e la [configurazione guidata](../skills/configuring-printer/SKILL.md).

- CPU e mesh servono per i due riferimenti. La prova CAD richiede `build123d`. La mancanza di OpenSCAD da sola non impedisce questo esempio Python.
- Per il controllo GPU cerca il dispositivo effettivo, i 24 GB di memoria e `ai3d_local_pixal3d`. Verifica anche `dump_post` e `fov` nella CLI locale. Se un percorso è bloccato, continua quelli indipendenti.
- Se mancano dipendenze, esegui solo la simulazione indicata da `missing_actions`. Per esempio `python scripts/u1 setup-pack ai3d-local --multiview --dry-run`. Verifica quali pesi copre davvero. Il pacchetto base TRELLIS.2 e la build multivista non attestano la presenza dei pesi Pixal3D. Per quest'ultimo il router indica circa 8,24 GB aggiuntivi più componenti condivisi. Prima di ogni installazione chiarisci dimensioni, licenze e hardware e attendi conferma.

### 2. Verificare i due modelli di confronto

I file trasferiti da Git sono i **3MF**. Gli STL delle vecchie sessioni possono mancare sul secondo PC. Usa direttamente i due progetti per il controllo geometrico.

```powershell
foreach ($file in @($modelloA, $modelloB)) {
    $risultato = python scripts/u1 dfam $file | ConvertFrom-Json
    $risultato | Select-Object src,ok,watertight,fits_safe_bed,extents_mm,bed_contact_area_mm2,min_wall_mm,min_wall_at_mm,issues,error | ConvertTo-Json -Depth 5
}
```

| Riferimento a 150 mm | Ingombro X × Y × Z in mm | Appoggio in mm² | Parete campionata in mm | Punto XYZ da ispezionare in mm |
| --- | --- | ---: | ---: | --- |
| [A · Rodin da foto](../models/donna_nera_oro/rodin_orig_mcp/part.3mf) | 98,455 × 71,194 × 150 | 2.073,72 | 0,590 | −42,797 / 8,589 / 77,453 |
| [B · Rodin da grigio](../models/donna_nera_oro/rodin_mv/part.3mf) | 97,222 × 82,604 × 150 | 2.173,16 | 0,329 | 37,345 / −14,375 / 76,912 |

**Come leggere il risultato.** Il 23 dicembre 2026 il controllo sui due 3MF ha confermato i valori della tabella, già rilevati sugli STL locali. Entrambi i modelli sono chiusi e rientrano nel volume sicuro. Con la soglia del profilo U1 di 0,8 mm è atteso `ok: false` con `thin_wall` e un avviso per gli sbalzi. Il controllo ha individuato un punto da verificare in sezione e nei percorsi dello slicer. Il pezzo resta da validare prima della consegna. L'errore DfAM può restituire codice di uscita 1. Se non ottieni il rapporto o leggi un errore di caricamento, la prova è incompleta.

Le profondità d'ingombro dei due file differiscono di 11,410 mm negli assi salvati. Per stabilire quale sia più fedele servono lo stesso allineamento e un riferimento indipendente. Le sette anteprime per ciascuna variante sono già disponibili in [A](../models/donna_nera_oro/rodin_orig_mcp/preview) e [B](../models/donna_nera_oro/rodin_mv/preview).

### 3. Provare CAD e modifica di un file esistente

Questa prova è indipendente dai modelli AI. Usa l'[esempio parametrico incluso](../examples/hollow_hemisphere.py) per controllare che una riparazione conservi una cavità voluta. Avviala quando `doctor` rileva build123d e il percorso mesh è disponibile. Completa un controllo alla volta per limitare il consumo di RAM.

```powershell
$cartellaCAD = "$run/calotta"
New-Item -ItemType Directory -Path $cartellaCAD -ErrorAction Stop | Out-Null
python scripts/u1 compile examples/hollow_hemisphere.py --timeout 360 -o "$cartellaCAD/originale.stl"
if ($LASTEXITCODE -ne 0) { throw "Controlla la compilazione CAD." }
python scripts/u1 mesh repair "$cartellaCAD/originale.stl" -o "$cartellaCAD/verifica.stl"
if ($LASTEXITCODE -ne 0) { throw "Controlla la copia riparata." }
python scripts/u1 preview "$cartellaCAD/verifica.stl" -d "$cartellaCAD/viste" --views iso,front,right,rear,left,top,bottom --size 480,420
python scripts/u1 dfam "$cartellaCAD/verifica.stl"
```

**Atteso.** Diametro esterno 80 mm, altezza 40 mm, parete nominale 1,6 mm. Nel fondo deve vedersi un bordo ad anello attorno alla cavità. La superficie del materiale deve restare chiusa. Se la cavità si è riempita o l'equatore è diventato un disco pieno, la prova fallisce anche se il software segnala una mesh chiusa. Conserva entrambe le versioni.

**Prova locale riuscita.** Con build123d 0.14.0 la copia riparata misura 80,000 × 79,984 × 40,000 mm, ha una parete minima campionata di 1,599 mm e appoggia su 393,98 mm². Le sette viste confermano la cavità. DfAM superato con un avviso sugli sbalzi. Il limite di 360 secondi lascia margine al caricamento delle librerie CAD, che qui ha superato i 120 secondi della configurazione standard.

### 4. Riprodurre il controllo GPU a una vista

**Scopo limitato al fronte.** Questa prova serve a controllare ambiente, ritaglio, inclinazione e qualità iniziale. Le altre tre foto restano disponibili per verificare cosa il motore ha inventato. Il valore 49,13° riprende la prova storica sul fronte. Manca una focale EXIF utilizzabile, quindi va trattato come ipotesi.

```powershell
$prova = @(
    "scripts/u1", "photo", $foto, "-d", "$run/pixal_1536",
    "--engine", "pixal3d", "--height-mm", "150",
    "--resolution", "1536", "--seed", "42", "--fov", "49.13",
    "--dump-bg", "--keep-parts", "--solidify", "--level-tilt",
    "--target-faces", "1200000"
)
$sim = python @prova --dry-run | ConvertFrom-Json
$sim | ConvertTo-Json -Depth 8
```

La simulazione controlla input e percorso. Per l'originale del branch l'impronta SHA-256 inizia con `3a6d63d98305`. Una simulazione riuscita può ancora indicare hardware o pesi mancanti. Se il profilo e il ritaglio previsto sono corretti e vuoi eseguire il test locale, usa questo blocco.

```powershell
if ($sim.ok -and $sim.dry_run -and $sim.route.ready -and $sim.route.profile_configured -and
    -not ($sim.route.missing_actions | Where-Object { $_.blocking })) {
    python @prova
} else {
    Write-Output "Prova GPU sospesa. Controlla il profilo, il motore e le dipendenze indicate sopra."
}
```

Leggi `$run/pixal_1536/`. Se esiste `ai3d/cutout.png`, controlla anzitutto che non manchino ali, ricci o contorni scuri. Conserva `ai3d/job.json`, `ai3d/raw.glb`, `part.stl`, le sette immagini in `preview/`, `dfam.json` e, se presente, `bodies/toolmap.json`. Il programma può creare la geometria e poi segnalare un errore DfAM. Leggi il rapporto prima di rigenerare. Se manca memoria, conserva i log e prova 1024 in una cartella diversa. Una prova a 1024 va registrata come variante.

**Esito della sessione.** Mostra i risultati disponibili e le zone incerte. Prova anzitutto a spiegare *dove* si perde la somiglianza. La prima sessione finisce qui. Nessun caricamento, invio alla stampante o cambio di livello è necessario.

## Sviluppo

Le attività seguenti richiedono implementazione e test. Ogni fase produce un risultato riutilizzabile anche se la successiva resta bloccata. Confronta una sola variabile alla volta e conserva la soluzione precedente se una correzione peggiora un tratto già approvato.

### P0 · Costruire il confronto prima di cambiare generatore

**Da realizzare per primo.** Un confronto locale tra originale, eventuale elaborazione e modello proiettato sullo stesso scatto. Se nella copia di lavoro è già presente un visualizzatore, verificarne i limiti prima di estenderlo. Per ogni scatto registrare dimensioni, ritaglio, maschera, punti e curve osservabili, occlusioni, posa, focale e provenienza della stima. Conservare separatamente dati privati e risultati pubblicabili.

1. Preparare una ruota CAD con almeno un dettaglio asimmetrico, per esempio una cava, e una scultura di cui si possieda la mesh. Usare il 3MF Rodin come sorgente sintetica è valido solo per la prova di ricostruzione di quella mesh.
2. Renderizzare viste prospettiche con camere note. Conservare alcune viste nascoste a chi ricostruisce. Confrontare prima una posa corretta e una errata sulle medesime immagini. Iniettare poi un difetto noto nella forma, per esempio la rimozione di un dente. Il valutatore deve individuarlo anche se la sagoma globale cambia poco.
3. Misurare distanze fra contorni e punti in pixel, normalizzate per altezza del soggetto. Per la sola faccia riportare anche il valore rispetto all'altezza del viso. Separare le aree visibili dalle zone occluse. Per le superfici 3D con scala nota riportare scarto mediano, 95° percentile e massimo in mm per regione.
4. Vietare riallineamenti indipendenti di naso, bocca e altri dettagli per migliorare il punteggio. Usare una sola trasformazione globale per candidato e le stesse camere di confronto. Distinguere le osservazioni utilizzate nel calcolo da quelle rimaste fuori.

**Si prosegue se** il confronto riconosce le alterazioni note e una coppia identica resta entro l'errore numerico o di rasterizzazione misurato. Se due forme diverse spiegano le foto entro l'incertezza, mostrare la regione ambigua e indicare quale vista o misura le distingue.

### P1 · Correggere le camere e integrare il multivista

Nel [codice attuale](../src/u1tools/trellis.py) le viste aggiuntive ricevono azimut a passi di 90° e Pixal3D accetta una sola immagine. L'[implementazione ufficiale](https://github.com/TencentARC/Pixal3D/blob/master/inference_mv.py) usa invece [pesi multivista dedicati](https://huggingface.co/TencentARC/Pixal3D/blob/main/pipeline_mv.json) e una camera per scatto. Questa differenza orienta il primo sviluppo GPU.

- Aggiungere un adattatore separato sotto la CLI `u1`, con riconoscimento esplicito in `doctor` e `route`. Registrare versione, pesi, memoria massima, tipo di precisione, seed e viste effettivamente lette. Bloccare la richiesta se manca una vista. Conservare intatto il motore C++ già collaudato.
- Stimare le camere a partire da asse, ellisse del basamento e dettagli comuni. Usare più inizializzazioni, controllando punti indipendenti. [MapAnything Apache](https://huggingface.co/facebook/map-anything-apache) è un candidato per la stima iniziale. Se è disponibile l'oggetto, preferire una scansione metrica o una serie di fotografie sovrapposte con scala nota, luce diffusa e [COLMAP](https://colmap.github.io/tutorial.html).
- Salvare le trasformazioni camera→mondo in convenzione Blender/NeRF, il campo visivo orizzontale in radianti e la trasformazione inversa verso la verticale fisica. Riportare la prima camera al fronte canonico trasformando coerentemente tutte le altre.
- Il caricatore ufficiale ridimensiona a quadrato. Una foto 1200 × 1600 stirata direttamente diventa proporzionalmente più larga di un fattore 4/3. Con pixel quadrati e centro ottico centrato, aggiungere 200 px per lato e calcolare il nuovo campo visivo come `2 atan(1600 / (2 fx))`, con `fx` in pixel. Rettificare eventuale distorsione e aggiornare le intrinseche dopo ogni ritaglio. Verificare su un cerchio e sui punti di controllo. [Modello di proiezione](https://github.com/TencentARC/Pixal3D/blob/master/pixal3d/trainers/flow_matching/mixins/image_conditioned_proj.py).

**Si prosegue se** il modello supera il caso sintetico con pose note, le proiezioni conservano proporzioni e orientamento e nessuna vista è stata sostituita. Prima testare 1024, poi 1536 senza cambiare seme o inquadrature. La compatibilità della variante nativa con Windows e 24 GB resta da misurare.

### P2 · Rifinire solo dove esiste un errore osservabile

Partire dalla migliore forma per identità e proporzioni. Ottimizzare prima i grandi volumi, poi i profili, infine i rilievi. Per ogni dettaglio scegliere il metodo più semplice che supera la prova.

| Problema | Intervento da confrontare con l'originale | Motivo di scarto |
| --- | --- | --- |
| Pelle rigata | Attenuare solo la periodicità delle righe su una copia mascherata. Proteggere palpebre, labbra, narici e sopracciglia. | Cambia il profilo o sparisce un particolare vero. |
| Palpebra o labbro smussato | Ottimizzare la sola regione con le curve osservate e un bordo bloccato. Provare una patch ad alta risoluzione e trasferire solo il rilievo dopo registrazione. | Cambia espressione, asimmetria o raccordo. |
| Capelli e farfalle | Ricavare sagome, aperture e attacchi in più viste. Trattare ogni elemento sottile come corpo controllabile. | Sparisce un riccio, si chiude un vuoto o cambia il punto d'attacco. |
| Basamento irregolare | Verificare simmetria e sezioni, poi adattare il profilo di rivoluzione. Tenere separata la fascia floreale. | La nuova sezione contraddice una foto o una misura. |

**Esperimento Direct3D.** Confrontare la stessa base senza rifinitura, con correzione geometrica locale e con dettaglio derivato da [Direct3D-V3 1.1](https://github.com/DreamTechAI/Direct3D-V3). Nel percorso Python ufficiale, fornire una mesh allineata e un'immagine guida tramite `--coarse-mesh` evita VecShape e Qwen. La cascata standard parte da 512. La [CLI ufficiale](https://github.com/DreamTechAI/Direct3D-V3/blob/main/infer.py) documenta anche uno stadio isolato tramite checkpoint. Verificare il checkpoint 1536 e confrontarlo con la cascata. Non assumere l'esistenza di `start_from=1024`.

Prendere come riferimento i 15 passi e CFG 4 indicati a monte. Provare poi CFG 3,5 a parità di ogni altro parametro. Per la build C++ locale già collaudata mantenere `--d3d-max-tokens 56000` sotto 65535. Non trasferire automaticamente questi limiti o i flag fra le due implementazioni. Una mappa di normali generata è un suggerimento. Accettare solo modifiche confermate dagli originali.

**Si prosegue se** il dettaglio migliora nella regione prevista, lo scarto nelle zone protette resta sotto la tolleranza fissata prima della prova e la persona conferma la stessa identità nelle viste disponibili.

## Tre percorsi

### Da una descrizione

1. **Funzione e quote.** Definire ingombri, superfici di riferimento, carichi attesi, movimenti, materiali e giochi. Tradurli in schizzi e solidi parametrici. Conservare il sorgente e, se possibile, lo [STEP](https://build123d.readthedocs.io/en/stable/reference/import_export.html). Ricontrollare le quote dopo esportazione e provare gli accoppiamenti agli estremi delle tolleranze.
2. **Design e oggetti ibridi.** Bloccare sedi e attacchi. Costruire volumi con sezioni, curve guida e superfici di rivoluzione. Riservare il contributo generativo alle forme libere. Cambiare un ornamento deve lasciare intatte le superfici funzionali.
3. **Scultura originale.** Preparare il soggetto con `u1 concept`. Dopo approvazione del concept, sviluppare una prima massa tridimensionale. Far approvare proporzioni, profilo, retro e vuoti su render dello stesso volume prima di rifinire. Conservare il collegamento al concept approvato e usare il flusso [da descrizione](../skills/creating-organic/SKILL.md).

### Da una foto o un disegno

**Ingranaggio.** Cercare disegno quotato, scala o campione misurabile. Rettificare il piano, stimare centro e numero dei denti dalla ripetizione angolare, sovrapporre i settori e conservare gli scarti dente per dente. Provare un'evolvente se spiega i fianchi osservati. Per una sagoma libera conservare la curva disegnata. Verificare modulo, angolo di pressione, [correzione di profilo](https://khkgears.net/new/gear_knowledge/gear-nomenclature/intermeshing-pitch-circle.html), elica, larghezza, foro e cava. Un solo diametro non determina tutte le quote. Per una coppia funzionale controllare interasse, gioco e un giro intero prima del campione fisico. Un dente sbagliato invalida la replica.

**Volto.** Conservare espressione, asimmetrie, distanze relative e profilo naso–labbra–mento. Per un volto reale usare immagini con espressione coerente. Per la scultura seguire le linee effettivamente scolpite. Nessun miglioramento estetico automatico. Se manca il profilo, mostrare alternative compatibili e chiedere la vista che le distingue meglio. Nessuna vista sintetica aggiunge una misura indipendente.

**Donna nera e oro.** Leggere le immagini in base al contenuto. Le indicazioni angolari storiche sono stime. Le fotografie sono il riferimento per tutti i motori, Rodin compreso.

| Foto originale | Elementi da controllare |
| --- | --- |
| [Fronte](../models/donna_nera_oro/input_orig/scultura_donna_nera_oro_v1.jpg) | Palpebre chiuse, arco delle labbra, mento, cinque farfalle, distanza fra mento e ala, discesa del drappo |
| [Tre quarti destro, file 02](../models/donna_nera_oro/input_orig/02_scultura_donna_nera_oro_retro.jpg) | Profilo nasale, mandibola, sovrapposizione delle ali, spalla e taglio laterale |
| [Retro, file 01](../models/donna_nera_oro/input_orig/01_scultura_donna_nera_oro_lato.jpg) | Chignon, ornamento, lunghezza delle ciocche, ricci sospesi e aperture |
| [Lato sinistro, file 03](../models/donna_nera_oro/input_orig/03_scultura_donna_nera_oro_profilo.jpg) | Capelli davanti al volto, ali di taglio, attacchi, parte visibile del drappo |

Esempio di deriva già prima della generazione. Nel [fronte grigio](../models/donna_nera_oro/input_butterflies/front.jpg) è visibile un orecchio appuntito che lo scatto non documenta. Calcolando la distanza proiettata fra centro delle labbra e centro della farfalla accanto al mento, divisa per l'altezza del soggetto, si ottiene circa **12,2% nella foto e 23,0% nel grigio**. I punti manuali sono rispettivamente (696,544) e (785,669) su 1262 px, poi (579,334) e (728,487) su 927 px. Lo scarto include inquadratura e prospettiva. Non convertirlo in mm né applicarlo direttamente ai vertici.

### Da un file 3D esistente

1. Aprire una copia con `u1 mesh inspect` per STL, OBJ, GLB o 3MF. Registrare unità, assi, corpi, trasformazioni, cavità, materiali e attributi dello slicer. Per STEP usare il percorso CAD. Se la richiesta è disegnata su uno screenshot, verificare la selezione da una seconda angolazione.
2. Definire tre zone prima di agire. La **zona richiesta** può cambiare, il **raccordo** ha un margine concordato e la **zona protetta** resta fissa. Per sedi o fori usare un operando CAD. Per spostare forme organiche usare una [deformazione locale vincolata](https://doc.cgal.org/latest/Surface_mesh_deformation/index.html). Per un elemento nuovo usare un innesto locale.
3. Riaprire l'esportazione e confrontare nelle coordinate del sorgente. A topologia uguale verificare i vertici protetti. Se la topologia cambia misurare la [distanza tra superfici nei due versi](https://doc.cgal.org/latest/Polygon_mesh_processing/group__PMP__distance__grp.html). Dichiarare se il massimo è campionato. Verificare anche la conservazione di componenti, colori, cuciture e supporti. Un passaggio intermedio in STL non conserva questi attributi.
4. Provare due modifiche campione. Allargare il foro di una ruota e verificare ogni dente. Rinforzare un attacco della scultura e verificare che il viso resti identico. Se cambiano zone escluse, scartare la variante.

## Collaudo

Tenere **due versioni distinte**. La prima conserva il modello fedele alle fonti. La seconda include solo gli adattamenti autorizzati per la stampa. Registrare la differenza tra le due, incluse compensazioni, tagli, rinforzi e cambi di scala.

| Verifica | Cosa deve risultare |
| --- | --- |
| Identità | L'utente riconosce i tratti del soggetto. Ogni difetto decisivo è risolto o esplicitamente aperto. |
| Geometria | Quote e profili rientrano nelle tolleranze fissate prima del test. Le parti senza dati restano indicate come ipotesi. |
| Stampa | Ispezionate le sette viste, compreso il fondo. `u1 dfam` supera i controlli per ogni corpo. Sono verificati ancoraggi, spessori, appoggio, sbalzi e cavità. |
| Percorsi | Per il livello 0 verificare manualmente gli strati nello slicer. Per livelli già autorizzati usare `u1 slice` e `u1 check-gcode`. Controllare isole, supporti rimovibili, cuciture, dettagli e altezza completa. |
| Oggetto fisico | Dopo approvazione, provare un dettaglio alla scala e nell'orientamento finali. Poi misurare il pezzo completo o rifotografarlo dalle stesse pose. |

Per riprodurre le prove precedenti conservare Snapmaker Orca 2.4.2. Confrontare [2.4.3](https://github.com/Snapmaker/OrcaSlicer/releases/tag/v2.4.3) a parte sullo stesso progetto. Verificare anche `paint_seam` dentro `3D/Objects/*.model` quando presenti. Confrontare tempi e grammi solo fra varianti visivamente approvate. Nessun passaggio richiede di avviare automaticamente la stampa.

### Scheda di una prova

Copia questa scheda in `models/<caso>/run_<nome>/ESITO.md`. Conserva foto, rapporti che le incorporano, mesh e log in locale. Per confronti visivi usa etichette anonime prima di rivelare il motore.

| Campo | Da annotare |
| --- | --- |
| Obiettivo | Una sola ipotesi, candidato di confronto e criterio di scarto |
| Riproducibilità | Commit, ambiente, GPU, versione e licenze dei pesi, parametri completi, seed, tempi e picco di memoria |
| Dati | Originali e impronte, maschere, camere, scala, viste usate e controlli tenuti fuori |
| Risultato | Sette viste, dettagli persi, quote, errori per regione, aree nascoste, esito DfAM |
| Decisione | Conservare, correggere o scartare. Indicare il motivo e la prossima singola prova. |
| Stato fisico | Slicing e stampa verificati, falliti o ancora da provare |

Prima di integrare nuovi motori, ricontrollare licenza territoriale e commerciale di ogni componente, inclusi [DINOv3](https://github.com/facebookresearch/dinov3/blob/main/LICENSE.md) e i pesi di terzi. Per il cloud ottenere consenso sulle foto e sulla spesa del singolo lavoro. Per ogni modifica al codice eseguire `.venv\Scripts\python.exe -m pytest` dalla radice. Promuovere la soluzione solo dopo prove ripetibili, confronto con i risultati precedenti e approvazione.

**Materiale del branch** · [Indice del progetto](../PROJECT_INDEX.md) · [Requisiti](REQUIREMENTS.md) · [Ricerca e ipotesi precedenti](PIPELINE_RND.md) · [Esito P1+P2](ESITO_P1_P2_RTX3090.md) · [Benchmark VLM→3D](ESITO_BENCHMARK_VLM_3D.md) · [Tuning Locale RTX 3090](ESITO_TUNING_LOCALE_RTX3090.md) · [Diario delle prove](../models/donna_nera_oro/PIANO_DONNA_NERA_ORO.md) · [Tavola dalle foto](../models/donna_nera_oro/CONFRONTO_ORIG_LOCALE_VS_RODIN.png) · [Tavola dal grigio](../models/donna_nera_oro/CONFRONTO_LOCALE_VS_RODIN.png)
