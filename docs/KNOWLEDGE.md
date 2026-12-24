# Manuale Operativo — Base di Conoscenza Universale

Questo file è il **manuale operativo esteso** collegato a [`AGENTS.md`](../AGENTS.md) (unico file agente nella radice del repository).
Va letto prima di generare geometria, codice CAD, file slicer o comandi macchina.
In caso di dubbio, **non inventare**: consulta la scheda hardware della stampante attiva (`printers/<id>.md`), il profilo attivo (`.u1/profile.json`) e le fonti ufficiali; se resta ambiguità, **fermati e chiedi**.

Harness-agnostico: nessuna cartella per-vendor (`.claude/`, `.cursor/`, `.grok/`). File agente unico nella radice in [`AGENTS.md`](../AGENTS.md), mappa di ingresso in [`PROJECT_INDEX.md`](../PROJECT_INDEX.md), procedure in [`skills/`](../skills/README.md), profili macchina in `printers/`, CLI deterministico in `python scripts/u1`.

---

## 0. Missione e Architettura Multi-Stampante

Portare un utente — anche alla sua prima stampa 3D — da un'idea, una foto o una mesh a un **modello 3D verificato per la stampa** su:

1. **Snapmaker U1** (supporto completo: 4 toolhead indipendenti `T0`–`T3`, `moonraker-u1`, `print_task_config`, `filament_detect`, Snapmaker Orca) → scheda: [`printers/snapmaker_u1.md`](../printers/snapmaker_u1.md).
2. **Qualsiasi stampante Klipper / Moonraker** (Voron, Creality K1/K2/Ender-3 V3, Elegoo Neptune 4, QIDI, Sovol, …) con discovery dinamico degli oggetti Klipper (`moonraker-generic`) → scheda: [`printers/klipper_generic.md`](../printers/klipper_generic.md).
3. **Qualsiasi stampante FDM in modalità Slicer-First** (Bambu Lab, Prusa, Marlin, Snapmaker Artisan/J1/A-series, ecc.) con `.3mf` standard conforme 3MF Core (colori `#RRGGBB` + `Metadata/model_settings.config`) e parametri DfAM personalizzati → scheda: [`printers/fdm_generic.md`](../printers/fdm_generic.md).

Tutti i vincoli numerici di macchina (volume piatto `bed_mm` / `safe_bed_mm`, ugello `nozzle_mm`, numero estrusori, T max ugello/letto, slicer, backend di rete, livello di autonomia) risiedono nel profilo locale **`.u1/profile.json`** e vengono letti automaticamente dal CLI (`u1 dfam`, `u1 assemble`, `u1 handoff`, `u1 open`, `u1 slice`, `u1 check-gcode`, `u1 printer`).

---

## 1. Tre Livelli di Autonomia (Opt-in Progressivo)

Il livello di autonomia è configurato in `.u1/profile.json` (`autonomy_level`) e **applicato direttamente dal codice Python** (non solo dal prompt):

| Livello | Modalità | Cosa produce / esegue | Chi avvia la stampa |
| --- | --- | --- | --- |
| **Livello 0** *(default rapido)* | **Slicer-First** | Geometria → preview PNG → `dfam` → conferma visiva → `part.3mf` (anche multicolore) + istruzioni + `u1 open` | L'utente clicca *Slice* e *Print* nello slicer |
| **Livello 1** *(semi-auto)* | **Prepara e invia** | Tutto il Livello 0 + `u1 slice` validato + riepilogo umano (tempo/grammi/sicurezza) + `u1 printer upload` (`print=false`) | L'utente preme *Stampa* sul touchscreen / Fluidd |
| **Livello 2** *(stampa guidata)* | **Safety Gate** | Tutto il Livello 1 + `u1 printer preflight` deterministico (G-code valido, stampante `standby`, filamento/ugello se esposti, eventuale foto camera fresca) + conferma esplicita su piatto libero (`AVVIA STAMPA` o `START PRINT`) | Il CLI invia `start` solo dopo tutti i gate superati |

- Se l'utente è a Livello 0, non sommergerlo con IP, API o Moonraker: consegnagli il `.3mf` pronto, ma alla fine puoi menzionare in una riga che, se vuole, può anche attivare stime di stampa o invio in Wi-Fi.
- Il passaggio da Livello 0 → 1 → 2 avviene **solo su scelta esplicita dell'utente** (`u1 profile set --autonomy 1|2`).

---

## 2. Discovery Iniziale e "Vestizione" (Prima Sessione)

Procedura dettagliata: **`skills/configuring-printer/SKILL.md`**.

Prima di progettare il primo pezzo, controlla se `.u1/profile.json` esiste con:

```bash
python scripts/u1 discover
```

Se `profile.configured` è `false`, proponi all'utente due vie (senza gergo tecnico):
- **Modalità Rapida (1 risposta):** scegli un preset pronto (Snapmaker U1, Klipper generica, Bambu Lab, Prusa, Ender-3 V3, Voron o FDM generica 220³) e si parte subito.
- **Modalità Guidata (3–4 domande brevi, una per volta):** modello stampante / dimensioni piatto, slicer già installato (proponendo quelli trovati da `u1 discover`), e se vuole fermarsi al file `.3mf` (Livello 0) o collegarla in rete (Livello 1/2).

Salva con `python scripts/u1 init ...` (e `--auto-flatten` se lo slicer supporta CLI).

---

## 3. Formati File e Pipeline Obbligatoria

Leggi `u1 doctor`, quindi `u1 route CASO` (aggiungendo `--need-slice` se servono stime tempo/grammi o Livello 1/2). Se `missing_actions` non è vuoto, esegui prima eventuali `dry_run_command`, informa l'utente su cosa manca e sul peso approssimativo del download e **attendi consenso esplicito** prima di installare OpenSCAD, slicer o pack (`u1 setup-pack PACK`). Per prerequisiti e licenze consulta [REQUIREMENTS](REQUIREMENTS.md).

| Caso | Skill | Comando | Pack |
| --- | --- | --- | --- |
| `cad` per quote, parti funzionali e incastri | compiling-cad | `u1 compile` | core + OpenSCAD o `cad` |
| `mesh` per modifiche a file esistenti | editing-mesh | `u1 mesh` | core, `mesh-edit` per voxel |
| `photo` da una o 3–4 viste (locale / fal) | image-to-3d | `u1 photo` | `ai3d-local` o `ai3d-cloud` con consenso |
| `photo` / `organic` via Hyper3D Rodin MCP | rodin-mcp | `u1 route photo\|organic --engine rodin-mcp` | MCP `https://api.hyper3d.com/api/mcp` (OAuth) o `@hyper3d/cli` |
| `organic` per una scultura originale | creating-organic | `u1 concept` → approvazione immagine → `u1 photo --concept` o Rodin MCP | strumento immagini + pack foto / Rodin MCP |

Il generatore propone una forma. Conserva il GLB originale, il seed quando disponibile e le viste approvate. L'inferenza può variare. Se il binario locale non offre `--view`, il risultato di `ai3d_local_multiview` resta falso. Non scartare foto né passare al cloud di nascosto. Per il cloud ottieni consenso specifico a invio e spesa per ogni lavoro.

- **Modello** da CAD o mesh → `.stl` per corpo → **`.3mf`** (con colori `#RRGGBB` e `Metadata/model_settings.config`).
- **Macchina (prodotto solo dallo slicer con profili flattened):** `.gcode` / `.gcode.3mf`, sempre validato da `u1 check-gcode`.

**Un LLM non deve mai scrivere `.gcode` a mano né inventare vertici STL come testo.**

```text
Richiesta utente
    │  (se manca .u1/profile.json → configuring-printer: discover + init)
    │  (allineamento semplice: funzione, foto/link, mm, colori, materiale)
    ▼
u1 compile / u1 mesh / u1 photo (anche da concept approvato)
    ▼               → part.stl o toolmap.json
u1 preview       → PNG iso/top/front/right (controllo visivo)
u1 dfam          → watertight, piatto, sbalzi, pareti minime deterministiche
    │  se fallisce o la forma è errata, correggi CAD o mesh (max 3)
    │  altrimenti attendi approvazione visiva del modello
    ▼
u1 handoff       → part.3mf + card personalizzata per lo slicer attivo (+ .stl backup)
    │
    ├─ Livello 0 → u1 open part.3mf (oppure consegna file + guida semplice)
    ├─ Livello 1 → u1 slice → u1 check-gcode → riepilogo umano → u1 printer upload (print=false)
    └─ Livello 2 → u1 printer preflight → conferma umana "AVVIA STAMPA" / "START PRINT" → u1 printer start
```

---

## 4. Regole DfAM Universali (scalate sul profilo attivo)

Usa i valori del profilo attivo (`nozzle_mm`, `bed_mm`, `safe_bed_mm`, `extruders`). Default tipici per ugello **0.4 mm** (se `nozzle_mm` cambia, scala proporzionalmente):

| Feature | Regola | Esempio a ugello 0.4 mm |
| --- | --- | --- |
| Inviluppo | ≤ `safe_bed_mm` di default (`--allow-full-bed` solo su richiesta esplicita) | U1: 250³ safe / 270³ max |
| Parete sottile | ≥ **2 × `nozzle_mm`** (2 perimetri) | ≥ **0.8 mm** |
| Dettaglio in XY | ≥ 1–2 × `nozzle_mm` | ≥ 0.4–0.8 mm |
| Pavimento / tetto | ≥ 4 layer (≥ 0.8 mm a layer 0.20) | ≥ 0.8 mm |
| Foro passante libero | nominale + 0.3 mm | Vite M4 → Ø 4.3–4.4 mm |
| Parete attorno a vite / inserto | ≥ 3 × `nozzle_mm` | ≥ 1.2 mm |
| Sbalzi senza supporti | ≤ `overhang_deg` (default **45°**) | Riorienta, aggiungi smussi o prevedi supporti |
| Appoggio sul piatto | Faccia piatta ampia (`bed_contact_area_mm2 ≥ 16 mm²`) | Mai "sfera appoggiata su un punto" |
| Snap-fit / incastri | Gioco 0.2–0.3 mm, raccordi interni | Evita spigoli vivi sollecitati |
| Testo in rilievo | Altezza ≥ 6 mm, tratto ≥ 2 × `nozzle_mm` | Tratto ≥ 0.8 mm |
| Multi-colore / multi-materiale | Un corpo per slot, max `profile.extruders` filamenti distinti per plate | U1: max 4 (`T0`–`T3`) |

---

### Qualità e risparmio per sculture

- Confronta silhouette, espressione, piani di luce e vuoti con il concept. Ispeziona anche il retro, la base e il lato che riceverà supporti. Una mesh chiusa può comunque perdere un'ala o un dito. Usa `--keep-parts` e `mesh split` prima di scartare corpi. Controlla `dfam toolmap.json` per campionare ogni parte indipendentemente. Il campionamento delle pareti non certifica ogni dettaglio.
- Una superficie curva vicina al piatto può sembrare un appoggio se si misurano solo i centri dei triangoli. `dfam` conta come piano le facce inferiori con tutti i vertici alla quota di base, anche su mesh fitte. Leggi `bed_contact_area_mm2`. La preview CPU permette di vedere il fondo anche senza OpenSCAD.
- Uno STL chiuso descrive il volume esterno. Il materiale effettivo dipende da pareti, riempimento, supporti e spurgo. Non svuotare automaticamente pezzi funzionali. Per una sfera decorativa valuta [due calotte](../examples/hollow_hemisphere.py) con il bordo sul piatto, la giunzione all'equatore e la chiusura della cupola verificata strato per strato. Lo 0% di riempimento è un'opzione solo se il tetto regge. Evita `voxel` sulle cavità intenzionali.
- Nel test con build123d 0.14 la calotta da 80 mm ha prodotto due triangoli degeneri ai poli. `mesh repair` li ha rimossi conservando la cavità e la parete minima campionata di 1,599 mm. Controlla sempre il file riesportato in preview e DfAM. Al contrario, su una mesh densa già `watertight` (es. scultura `1536` da 1,69M facce), la rimozione cieca di 1 triangolo sliver può aprire un foro: `mesh.py:_bodies` ora preserva la chiusura se la rimozione romperebbe `is_watertight`.
- **Regole operative AI 3D locale (`trellis.cpp` / RTX GPU, verificate sul campo):**
  1. *Remesh obbligatorio in `--no-texture`:* senza texture PBR (`pbr6` vuoto), `trellis-cli` salta il post-processing C++ ed esporta il raw FlexiDualGrid grezzo (milioni di facce e >100k micro-frammenti non-watertight). Usare `--dump-post` attiva invece il remesh watertight C++ `remesh_narrow_band_dc`.
  2. *Pinch-edge DC, micro-bolle interne e STL float32:* `remesh_narrow_band_dc` chiude i fori ma può lasciare spigoli pinch a 4 facce e micro-bolle interne a volume negativo (`volume <= 0`). `manifold3d.Manifold` li risolve in C++, mentre la separazione micrometrica dei soli pinch-vertex (`trellis.py` + fallback in `mesh.py:_export`) e lo scarto delle bolle `volume <= 0` preservano `watertight: true` anche dopo export STL float32.
  3. *Incisione rilievi (`--band 1`) e decimazione QEM:* `--band` auto (`res/512`) allarga l'offset DC a `1024`/`1536` per sopprimere speckle PBR (inutili in shape-only) e smussa i micro-rilievi → forzare **`--band 1`**. Evitare `manifold3d.simplify()` a tolleranza larga (crea faccette piatte su superfici organiche): usare la **decimazione GPU/C++ QEM** tramite `post-replay --geometry-res 1024 --no-remesh --no-bake --keep-components --faces N --dump-geometry` passando OBJ puri `v`/`f` (senza record `o`, aggirando il bug MSVC `/O2` di `post_replay.cpp:206` sui `.post`), seguita da un micro-taglio piano a `Z=0` per conservare l'area di appoggio; se QEM lascia uno spigolo aperto, restituire la mesh watertight integra anziché ricadere su semplificazioni greedy che sfaccettano le superfici lisce.
  4. *Scelta motore locale, cutout, prospettiva reale, solidificazione e limiti CUDA:*
     - **Audit cutout (`--bg-only` / `--dump-bg`, flag booleani senza argomento path):** su foto reali con sfondi complessi o superfici scure lucide, verificare sempre i ritagli BiRefNet prima dell'inferenza 3D e verificare l'angolo effettivo di ogni immagine dai pixel (mai fidarsi dei nomi file).
     - **TRELLIS.2** (condizionamento semantico DINOv3) supporta multi-vista reale con azimuth ed elevazione (`--view PATH:AZ:EL`, es. `:12` per foto smartphone riprese leggermente dall'alto, e `--refine-mesh` solo con `--model trellis`), ma su soggetti figurativi e ritratti ammorbidisce fisionomia e dettagli fini ai parametri veloci di default (`12` step, `blend-temp 2.0`, `1024`).
     - **`--engine pixal3d`** (proiezione pixel view-aligned, single-view, open-weights) migliora la fedeltà frontale senza copiare righe/micro-texture della foto; i suoi `.post` sono **già in frame glTF Y-up** (`post_to_glb(..., y_up=True)` evita la rotazione di 90° sul dorso), `--fov` va adattato all'ottica reale (es. `~30°` su render teleobiettivo studio vs `~49°` su smartphone) e le foto riprese dall'alto richiedono livellamento del piedistallo (`u1 mesh solidify --level-tilt`, piano SVD su 36 settori azimutali del bordo inferiore). Restando single-view, fianchi e retro sono dedotti e possono divergere dal soggetto reale.
     - **`--engine pixal3d-mv` / `u1 mv-reconstruct`** (runtime PyTorch isolato `venv-ai3d-mv`, `SDPA` + `FlexGEMM` + `CuMesh` + `o-voxel` + `NATTEN 0.21.6` compilati SM 86, shape-only senza texture/RMBG-2.0): usa camere calibrate in convenzione Blender/NeRF, padding quadrato senza stiramento 4/3, matting `BiRefNet` locale a framing 1:1 esatto, `u1 mv-check` (4 livelli di coerenza multi-vista con `report_only`, `mask_or_exclude` e `propose_2d_fix`), proiezione sparsa diretta sui soli `coords` attivi (riduce il picco VRAM a `1536` da `23,2 GiB` a `5,9–9,1 GiB` su RTX 3090) e carving visual-hull conservativo confidence-aware sullo Stage 1 (elimina lastre di fondo e appendici simmetriche allucinate). `MapAnything Apache` stima FoV (`±0,5°` su foto reali, `~1,2 s`, `~7,6 GiB` VRAM) e `depth_z`, ma su turntable con sfondo statico o 4 viste rade a 90° schiaccia le estrinseche verso `0°` → combinare `--estimate-cameras --azimuths` (modalità ibrida turntable) oppure fornire `--cameras` e verificare sempre `ESTIMATED_POSES_COLLAPSED` e `u1 mv-check`.
     - **`--engine direct3d`** (`Direct3D-V3`, MIT, anche via `--coarse-mesh` sopra una mesh multi-vista solida e chiusa o integrato in `u1 mv-reconstruct --refine direct3d`) preserva micro-dettagli ad altissima frequenza (e recupera l'identità `1:1` di volti piccoli dove `Pixal3D MV` sfoca per `5×5` patch DINOv3 + fusione `average`), **al punto da scolpire in 3D anche le righe di layer FDM o difetti fotografici presenti nell'input** → su foto di oggetti già stampati applicare prima un **filtro notch FFT mascherato sulla sola pelle** (proteggendo palpebre/labbra/capelli/dettagli) e normalizzare il framing delle foto a mano libera prima di `P1`; crasha `ggml_cuda_kernel_launch` se `--d3d-max-tokens > 65535` (limite hardware `gridDim.y/z` CUDA) e restringe la scala al default `20000` → usare `50000–56000` e **`--d3d-cfg` moderato (`2,8–3,5`) con `18–22` step** (su `donna_nera_oro` `cfg=2,8 / 22` step su fronte FFT elimina completamente la pelle ruvida e le righe FDM). **Attenzione a 3 accortezze verificate sul campo:** (a) scartare sempre prima le micro-sacche interne a volume negativo dello sparse Marching Cubes di Direct3D-V3, proteggere le superfici frontali con z-buffer ortografico (`w_rear = 0`), fondere solo il retro occluso (`-n_z > 0,35`) sulla base P1 via `cuBVH` e decimare con GPU QEM (`CuMesh.simplify`) direttamente da `1536³`; (b) risolvere eventuali pinch-edge STL float32 via `manifold3d` alla scala target (`150 mm`) + livellamento piedistallo SVD prima dell'export finale; (c) **mai** lanciare `Direct3D-V3` *senza* `--coarse-mesh` su ritagli ROI troncati (invoca `TRELLIS.2` Stage-1 `ss_flow.gguf` e collassa in una piastrella 2D piatta — per ROI testa/busto usare `Pixal3D 1536` con `--fov` stretto o passare un `--coarse-mesh` ritagliato da `P1`). Evitare inoltre deformazioni `RBF` sparse cieche su volti scultorei ad alta densità e ispessimenti ciechi multi-pass lungo la normale su solchi concavi (degradano l'anatomia 3D anche se le metriche 2D migliorano).
     - **Solidificazione lossless di gusci cavi:** il narrow-band DC a `1536` (`--band 1`) può produrre gusci sottili a fondo aperto (pochi cm³ e pochi mm² sul piatto). `u1 mesh solidify` (e `u1 photo --solidify`) riempie le fette 2D lungo Z, erode un nucleo interno sicuro (con chiusura per-fetta alla base) e lo unisce in booleana `manifold3d` lasciando intatto il 100% dei triangoli esterni e ripristinando appoggio piano a `Z=0`.
     - **Qualità prima della velocità e onestà visiva:** non sacrificare mai la qualità per ridurre i minuti di inferenza e non auto-valutare mai alta la somiglianza guardando una sola vista o la sola levigatezza; ispeziona sempre tutte le 7 viste (inclusi profili, retro e `bottom.png`) fianco a fianco con l'utente e verifica i vincoli di licenza territoriale (es. Hunyuan3D 2.0/2.1 esclude l'UE). I log specifici dei singoli test/benchmark vivono nei rispettivi documenti di caso studio (indicizzati da [PROJECT_INDEX.md](../PROJECT_INDEX.md)), non nelle regole generali.
  5. *Docs-first, matematica e pipeline composite multi-stadio (oltre il one-shot):* prima di scegliere o scartare modelli, checkpoint, parametri o librerie, consultare sempre la documentazione ufficiale aggiornata (il settore evolve più in fretta del training set). Quando un generatore one-shot non raggiunge la qualità richiesta, l'agente deve operare come **regista di pipeline composita** sfruttando matematica, geometria e moduli dedicati:
     - **Ortogonalità rigorosa nel multi-view open-source:** viste reali deviate dai `90°` (es. `~75°`) impastano profili e lineamenti nei multivista open; calibrare/rigenerare viste ortogonali a `90°` esatti prima della fusione.
     - **Separazione delle frequenze:** quando una sola passata globale deve gestire insieme superfici lisce (es. pelle) e dettagli affilati (es. capelli, modanature, ali), separare le frequenze per zone (maschere semantiche / blending di dettaglio ad alta frequenza o regolarizzazione Laplaciana/Taubin spazialmente variabile) oppure raffinare in spazio 2D su normal map coerenti (`3D → 2D → 3D`).
     - **Scomposizione ibrida e ROI:** sostituire geometrie analitiche, simmetriche o tornite (basamenti, filetti, cornici) e dettagli sottili/staccati con codice CAD / Blender procedurale (`Screw`, rivoluzioni, heightmap), e riservare l'alta risoluzione voxel (`Crop & Graft` o stadi superiori) alle sole regioni organiche hero.
- Leggi `decorative_strategy` come ipotesi per prove nello slicer. Modifica un parametro alla volta e confronta superfici, linee di giunzione, segni dei supporti e cambi di testina. Valuta tempi e grammi con `u1 compare-slices` solo fra varianti approvate. I risparmi restano stime fino a stampa misurata.
- **Supporti ad albero, cuciture dipinte e `.3mf` condivisi in Snapmaker Orca 2.4.2 (verificato sul campo):**
  1. *Cucitura dipinta nella mesh:* oltre a `seam_position` in `project_settings.config`, controlla sempre gli attributi `paint_seam` sui triangoli in `3D/Objects/*.model` — Orca conserva la cucitura dipinta dentro la geometria anche quando `seam_position = aligned`.
  2. *Supporti ad albero su sculture organiche (0,4 mm, layer 0,16 mm):* `tree_support_wall_count = 0` (*Auto*) genera tronchi a 2 pareti (+20 g / +1 h), mentre `support_threshold_angle = 18°` con `support_critical_regions_only = 1` in Snapmaker Orca 2.4.2 può gonfiare i supporti fino al ~45% della stampa; al contrario `30°` + solo aree critiche lascia decine di isole sospese. Baseline solida verificata: `tree_support_wall_count = 1`, `support_threshold_angle = 25°`, `support_critical_regions_only = 0`, `support_on_build_plate_only = 1`, `support_top_z_distance = 0,18 mm`, `support_interface_spacing = 0,2 mm` — stile **`organic`** per massima pulizia sbalzi e quasi zero micro-punte, **`tree_slim`** per risparmiare ~40 min.
  3. *Riproducibilità tra PC e crash CLI `--export-3mf`:* per ottenere tempi e grammi identici all'apertura su un altro PC, esporta il `.3mf` nativamente con la stessa versione di Snapmaker Orca (`2.4.2`), preset ufficiali `@Snapmaker U1` (`stainless_steel`, 4 slot filamento, senza `compatible_prints`) e non da OrcaSlicer upstream (`2.3.x`). Su Windows, Snapmaker Orca 2.4.2 CLI può andare in crash (`0xC0000005` dopo `calc_exclude_triangles`) se riceve `--export-3mf`: `src/u1tools/slice.py` gestisce il retry automatico senza `--export-3mf` leggendo direttamente `plate_1.gcode`.
  4. *Ottimizzazione Slicer-Aware (Docs-first) con 3 varianti di stampa:* dopo l'approvazione visiva del `.3mf`, individua sempre **lo slicer reale dell'utente** (Snapmaker Orca, OrcaSlicer, Bambu Studio, PrusaSlicer, Cura, …), consulta la **documentazione ufficiale** di quello slicer per i nomi reali dei parametri e proponi **3 versioni concrete** (*Massima Sicurezza & Dettaglio*, *Bilanciata*, *Rapida & Risparmio Materiale*) confrontando tempi, sicurezza del risultato e grammi. Quando lo slicer supporta CLI (`tiers.slicing = true`), genera le 3 varianti con `u1 slice --set KEY=VALUE`, validale con `u1 check-gcode` e confrontale con `u1 compare-slices`.
  5. *Hyper3D Rodin MCP opt-in guidato (`skills/rodin-mcp/SKILL.md`):* controlla sempre `capabilities` in `u1 doctor` (AI 3D locale, CAD, verifica immagini/mesh, Rodin MCP, slicer). Se Rodin MCP manca e serve un salto di qualità organica (o manca GPU locale), guida il setup di `https://api.hyper3d.com/api/mcp` (o `@hyper3d/cli`); se presente, verifica l'autenticazione OAuth e **chiedi sempre il consenso su un piano dettagliato prima di consumare crediti**, seguendo poi `u1 mesh` + `u1 preview` (7 viste) + `u1 dfam` + `.3mf`.

## 5. Sicurezza e Fail-Closed (Non Negoziabile)

### Vietato sempre

1. Scrivere `.gcode` / `.gco` a mano o "di ispirazione".
2. Inventare vertici STL come testo.
3. Inviare `print=true` durante l'upload (`u1 printer upload` rifiuta sempre `print=true`).
4. Inviare comandi di movimento, riscaldamento, toolchange, avvio o annullamento stampa senza conferma esplicita dell'operatore.
5. Superare `profile.max_nozzle_temp` o `profile.max_bed_temp` o `profile.extruders`.
6. Usare profili CLI con `"inherits"` non appiattiti (`u1 slice` li blocca; usare `u1 profiles sync`).
7. Assumere `T1 = Toolhead 1` su sistemi multi-estrusore (`T0` = Toolhead 1 / Estrusore 1 = `extruder`).
8. Ignorare errori di `u1 check-gcode` (temperature fuori limite, `X-nan`, densità filamento 0, macro start mancanti) o di `u1 printer preflight`.

### Regole di avvio stampa (Livello 2)

Il comando `u1 printer start <file> --confirm "AVVIA STAMPA"` (accetta anche `"START PRINT"`) **rifiuta via codice** l'avvio se:
- `autonomy_level < 2`;
- la frase di conferma non è esatta (un "ok" o "vai" non basta);
- `preflight` fallisce su qualunque gate hard (stampante non in `standby`/idle, file remoto assente, G-code non valido, filamento/ugello incoerenti quando esposti dal firmware).

La conferma che **il piatto è fisicamente libero** richiede sempre verifica umana esplicita (eventuale foto camera fresca via `u1 printer snapshot` è un ausilio, mai un sostituto del via libera umano).

---

## 6. Come Parlare con l'Utente (Obbligatorio)

L'utente potrebbe non essere un maker esperto. Parla chiaro, frasi corte, **una domanda alla volta**. Evita gergo tecnico (niente "manifold", "Moonraker", "Klipper", "G-code", "inherits") finché non serve davvero.

### Discovery del pezzo (prima di scrivere CAD)

1. **A cosa serve?** Una frase semplice.
2. **Hai una foto, uno screenshot o un link** di riferimento? Se no, procedi a parole.
3. **Misure in millimetri?** Se non le sa, proponi un default concreto e chiedi conferma ("Propongo 80 × 40 × 12 mm, va bene?").
4. **Uno o più colori/materiali?** Default 1 materiale su `T0` (se `profile.extruders > 1`, indica il massimo).
5. **Materiale?** Default **PLA** (avvisa se TPU/ABS richiedono attenzioni extra).

Riassumi il pezzo in **3 bullet** e attendi un "sì" prima di generare. Dopo `preview` + `dfam`, mostra almeno l'immagine isometrica e chiedi **"Ti sembra giusto? Manca qualcosa?"** prima di chiudere con `u1 handoff` (e eventuale Livello 1/2).

### Output minimo di un pezzo riuscito

```text
models/<nome>/part.scad            # oppure part.py, sorgente mesh o ai3d/raw.glb + job.json
models/<nome>/part.stl             # mesh compilata (o STL per corpo)
models/<nome>/preview/*.png        # anteprime verificate con vision
models/<nome>/part.3mf             # file pronto per lo slicer
models/<nome>/APRI_IN_*.md         # guida passo-passo personalizzata
models/<nome>/README.md            # quote, materiale, note
```

---

## 7. Mappa Architetturale del Repository

| Componente | Percorso | Ruolo |
| --- | --- | --- |
| File agente unico (radice) | `AGENTS.md` | Contratto universale, gate prontezza/conferma e regole non negoziabili |
| Mappa di ingresso | `PROJECT_INDEX.md` | Albero decisionale pronto/mancante e riferimenti ai flussi |
| Manuale operativo | `docs/KNOWLEDGE.md` | Regole DfAM, dialogo, qualità sculture, livelli 0/1/2, safety |
| Schede & preset stampanti | `printers/*.json`, `printers/*.md` | Snapmaker U1, Klipper generica, FDM generica, Bambu, Prusa, Ender-3 V3, Voron |
| Profilo utente locale | `.u1/profile.json` *(gitignored)* | Configurazione attiva della stampante dell'utente |
| Procedure | `skills/<nome>/SKILL.md` | 13 skill universali (inclusa `rodin-mcp`), mappa in `skills/README.md` |
| Ingressi e ottimizzazione | `src/u1tools/` | `route`, `setup-pack`, `mesh`, `concept`, `photo`, `compare-slices` |
| CLI deterministico | `python scripts/u1` → `src/u1tools/` | `doctor`, `discover`, `init`, `profile`, `profiles`, `compile`, `preview`, `dfam`, `assemble`, `handoff`, `open`, `slice`, `check-gcode`, `printer` |
| Backend di rete | `src/u1tools/backends/` | `none`, `moonraker-generic`, `moonraker-u1` |
| Bootstrap | `scripts/bootstrap.ps1` / `.sh` / `.py` | Installazione 1-comando via `uv` (Python 3.12 + OpenSCAD + rilevamento slicer) |

---

## 8. Registro Aggiornamenti

| Data | Cosa è cambiato | Fonte |
| --- | --- | --- |
| 2026-09-02 | Prima stesura robusta: specs, formati, T0–T3, pipeline code-to-CAD, safety, criticità wiki | wiki.snapmaker.com/en/snapmaker_u1, FAQ/u1, Orca QSG, QSG PDF V1.2.0, profili `Snapmaker U1`, repo Snapmaker u1-klipper / u1-moonraker |
| 2026-09-02 | Skill universali in `skills/`, CLI `u1`, requirements/bootstrap, QSG PDF → Markdown, pipeline allineata ai tool | Agent Skills spec, Orca CLI 2.3/2.4 (`--slice 0`), OpenSCAD CLI, Moonraker upload `print=false` |
| 2026-09-02 | Default = 3MF da aprire in Orca (`u1 handoff`). Interview per utenti non esperti. Bootstrap Mac+Windows | Snapmaker Orca QSG formati `.3mf` |
| 2026-12-07 | Evoluzione a toolchain universale multi-stampante: profili in `printers/` + `.u1/profile.json`, `u1 discover`/`u1 init`, auto-flattener profili slicer (`u1 profiles`), `u1 check-gcode`, backend modulari (`none`, `moonraker-generic` con discovery dinamico Klipper, `moonraker-u1`), livelli di autonomia 0/1/2 con Safety Gate deterministico (`preflight`, `AVVIA STAMPA` / `START PRINT`), fix 9 bug audit (B1–B9). Specifiche U1 spostate in `printers/snapmaker_u1.md` | Audit completo repository + scelte architetturali Fase 1 |
| 2026-12-17 | Ingressi CAD, mesh e scultura, ambienti isolati, controllo CPU di appoggio e dettagli, confronto delle varianti. Collaudo GPU, cloud reale e stampa fisica ancora aperti. | Test offline e [requisiti](REQUIREMENTS.md) |
| 2026-12-17 | Unificato il file agente nella radice (`AGENTS.md` unico; manuale spostato in `docs/KNOWLEDGE.md`), aggiunti `missing_actions` + `--need-slice` in `u1 route` e gate esplicito "verifica → informa → conferma → installa" prima dei download pesanti. | Refactoring UX agentica + `pytest` |
| 2026-12-17 | Primo collaudo reale su RTX 3090 (Windows, CUDA 13.5, `trellis-cli` `6b9d57fb`, Snapmaker Orca v2.4.2): aggiunti rilevamento `snapmaker-orca.exe`, iniezione CUDA PATH Windows, remesh `--dump-post` + `--band 1`, separazione pinch-edge float32 STL, filtro bolle interne DC, guard sliver in `mesh.py` e tolleranza stretta `0.0001` (con nota sul bug MSVC `post_replay.cpp:206`). Documentate le regole generali sui limiti di fedeltà figurativa di TRELLIS.2/DINOv3 e sul controllo di basi cave; metriche e verdetti dei singoli benchmark mantenuti nei documenti di caso studio dedicati. | Collaudo GPU RTX 3090 + `pytest` |
| 2026-12-20 | Collaudo completo slicing CLI/GUI su Snapmaker Orca 2.4.2 (Windows): audit `.3mf` cross-slicer (OrcaSlicer `2.3.6` vs Snapmaker Orca `2.4.2`, `nozzle_type`, trappola *Trasferisci*, `paint_seam` nella mesh, ablazione supporti `organic` vs `tree_slim` e `wall_count=1` / `25°` / `critici=OFF`, warning PLA `1000C001`). Corretti 2 bug reali del toolkit: lettura BOM `utf-8-sig` in `profiles_flatten.py` (evita fallback su `@M1`) e parsing `M83`/`G90`/`E.xxxx`/`G2-G3` in `gcode_check.py` (copertura `extrusion_bbox` a piena altezza Z). | Collaudo Snapmaker Orca 2.4.2 + `pytest` |
| 2026-12-23 | Consolidate le lezioni dal confronto locale vs cloud Rodin (`AGENTS.md`, `docs/KNOWLEDGE.md`, `skills/image-to-3d`) e aperto il brief di ricerca non prescrittivo `docs/PIPELINE_RND.md` sul branch `feature/artwork-pipeline`: principio *Docs-first & Math-first*, regia VLM multi-stadio, separazione delle frequenze, ortogonalità rigorosa a `90°`, `cfg` moderato su superfici lisce, scomposizione ibrida procedurale + organica e copertura di tutti e 3 i flussi (descrizioni, immagini, modifiche file esistenti). | Analisi comparativa Sessioni 1–3 + revisione architetturale ProjectLearns |
| 2026-12-23 | Validati sul campo `P0` (`eval3d`), `P1` (`cameras`, `mv-check` con maschere regionali per banda e protezione `front`, `Pixal3D MV` nativo + `MapAnything Apache` su RTX 3090 con proiezione sparsa e carving Stage 1) e la pipeline composita `P1 → P2` (`u1 mv-reconstruct --refine direct3d` + `fuse-p2`: filtro sacche negative Marching Cubes, fusione direzionale del retro occluso sulla base MV via `cuBVH`, QEM GPU diretta da `1536³` + chiusura `manifold3d`). Documentati esiti e tavole visive in [ESITO_P1_P2_RTX3090.md](ESITO_P1_P2_RTX3090.md). | Collaudo GPU RTX 3090 (`asymmetric_gear`, `synthetic_sculpture`, turnaround reale con incoerenze) + `pytest` |
| 2026-12-24 | Completati benchmark **Harness-Native VLM → 3D** ([ESITO_BENCHMARK_VLM_3D.md](ESITO_BENCHMARK_VLM_3D.md)) e **tuning locale RTX 3090** su `donna_nera_oro` (`D1–D3`) e `test_swing` (`S1–S4`) ([ESITO_TUNING_LOCALE_RTX3090.md](ESITO_TUNING_LOCALE_RTX3090.md)): aggiunta normalizzazione framing VLM + de-striping FFT pelle (`cfg=2,8`, `22` step), maschere confidenza VLM v4 su mani/arti, esclusione warping `RBF` cieco sul volto / ispessimento cieco normale / Direct3D ROI senza coarse, e fix auto-retry senza `--export-3mf` in `src/u1tools/slice.py` per crash CLI Snapmaker Orca 2.4.2 (`0xC0000005`). | Collaudo GPU RTX 3090 + Snapmaker Orca 2.4.2 + `pytest` |

Quando aggiorni: aggiungi una riga, non riscrivere la storia.
