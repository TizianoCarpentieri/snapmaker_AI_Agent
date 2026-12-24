# Pipeline R&D Brief — Ricerca di Pipeline 3D d'Eccellenza (Branch `feature/artwork-pipeline`)

Questo documento è l'hub di ricerca aperto per **agenti avanzati** (es. Astra / modelli frontier) che lavorano su questo branch per progettare, sperimentare e validare **pipeline 3D stampabili di livello grandioso (`10/10`, mai solo "decenti")** prima di promuovere le soluzioni vincenti su `main`.

> **Come usare questo documento:** leggi qui il mandato, i fatti già verificati e le frontiere aperte senza farti ingabbiare dai vecchi tentativi. I risultati sperimentali verificati su RTX 3090 (con tavole grafiche complete) vivono in [ESITO_P1_P2_RTX3090.md](ESITO_P1_P2_RTX3090.md), [ESITO_BENCHMARK_VLM_3D.md](ESITO_BENCHMARK_VLM_3D.md), [ESITO_TUNING_LOCALE_RTX3090.md](ESITO_TUNING_LOCALE_RTX3090.md) e nel caso studio [models/donna_nera_oro/PIANO_DONNA_NERA_ORO.md](../models/donna_nera_oro/PIANO_DONNA_NERA_ORO.md).

> **Aggiornamento verificato (24 dicembre 2026, con giudizio visivo diretto dell'utente):** le ipotesi di Sezione 5 sono state testate sul campo su `donna_nera_oro` e `test_swing`:
> - **Progressi verificati (ma ancora parziali, ~`+0,5` voti complessivi rispetto ai test precedenti — ancora lontani da uno standard decente rispetto a Rodin):** il de-striping FFT sulla pelle + `cfg=2,8–3,0` (`18–22` step) su `Direct3D-V3 1536 --coarse-mesh` pulisce il solo **fronte** di `donna_nera_oro` (`D3`); su `test_swing`, `S2` (con maschere mani VLM v4) migliora inclinazione corde/dondolio e profilo mentre `S3` fa meglio mani/polsi ma perde il dondolio; `VLM-Blueprint` eccelle su basette CAD, corde elicoidali e `.3mf` 4-colori; `Pixal3D 1536` ROI (`S4b`) aumenta la pienezza facciale 3D ma sdoppia le corde.
> - **Limiti ancora aperti sul locale:** su `donna_nera_oro` (`D3`) **entrambi i lati destro e sinistro restano completamente sbagliati rispetto all'originale** (oltre a retro/chignon ruvido); su `test_swing` le rocce sotto l'altalena restano scadenti sia in `S2` sia in `S3` e il volto rimane lontano da Rodin.
> - **Scartate definitivamente:** warping facciale `RBF` sparso su mesh scultoree (`Strada 2`), ispessimento cieco multi-pass lungo la normale su micro-solchi concavi e `Direct3D-V3` senza `--coarse-mesh` su ritagli ROI troncati (`S4a`, collassa in lastra 2D piatta).
> - **Frontiere aperte:** integrazione opt-in Rodin Gen-2.5 MCP + rifinitura VLM/CAD/Blender (oggi unica strada già vicina a `10/10`), eventuale valutazione locale normal-bridged (`Hi3DGen` MIT) / `Crop & Graft` pulito, e stampa fisica su Snapmaker U1.

---

## 1. Obiettivo Finale (3 Assi di Eccellenza)

Trovare e rendere replicabili (via CLI `u1`, script, software locali e/o architetture ibride opt-in) le migliori pipeline possibili per produrre modelli 3D realmente stampabili in FDM a partire da:

1. **Descrizioni & brainstorming → 3D stampabile grandioso**
   - Sfruttare la capacità dei modelli frontier di produrre ragionamenti matematici/geometrici rigorosi, codice parametrico e render 2D di altissima qualità per ottenere **oggetti fisici eccezionali** (componenti meccanici/funzionali, oggetti di design, sculture complesse, insiemi ibridi CAD + organico).
2. **Immagini (foto reali o render 2D) → 3D fedele `10/10`**
   - Superare il tetto dei generatori 3D one-shot locali (`≤ 6,5/10` su ritratti/busti hero nei test finora svolti) tramite pre-processing scientifico, multi-view geometricamente rigoroso, normal bridging, raffinazione composita multi-stadio e/o architetture ibride locale + cloud.
3. **Modifiche a file 3D esistenti (`STL`, `OBJ`, `3MF`, `GLB`, CAD) da descrizioni o immagini esplicative**
   - Andare oltre le operazioni base di `u1 mesh` (repair/scale/cut/boolean/split/solidify): edit chirurgici localizzati, sostituzione di parti con geometrie procedurali esatte, fusione/innesto (`Crop & Graft`), frequency-split blending e rifinitura scriptata con verifica visiva prima/dopo.

---

## 2. Mandato Operativo per l'Agente (Mente Libera, Metodo Rigoroso)

1. **Research-First & Docs-First (mai affidarsi solo al training set):**
   - Modelli 3D open-weights, checkpoint quantizzati, `trellis.cpp`, `Pixal3D`, `Direct3D-V3`, `Hi3DGen`, estrattori di normali/depth, ricostruzione neurale (`2DGS`/`NeuS2`), librerie CUDA/PyTorch, API Blender `bpy`, slicer e servizi cloud evolvono più velocemente di qualsiasi training cutoff.
   - **Prima di proporre, implementare o scartare una tecnologia o un parametro, consulta sempre documentazione ufficiale, repository upstream, release notes e paper aggiornati.**
   - Verifica sempre **3 vincoli reali** prima di installare o eseguire: (a) **licenza territoriale UE** *(nota: Hunyuan3D 2.0/2.1 esclude l'UE)*, (b) **VRAM e compatibilità reale sulla macchina** (`u1 doctor`), (c) **consenso esplicito dell'utente** prima di download pesanti, installazioni di nuovi software o chiamate cloud a pagamento.
2. **Math-First & Geometry-First:**
   - La matematica e la geometria sono il superpotere degli LLM avanzati — non limitarti a lanciare un generatore neurale come scatola chiusa.
   - Tratta il PC come un laboratorio completo: GPU dedicata (`RTX 3090 24 GB`, CUDA), Python, `OpenSCAD`, `build123d`, `manifold3d`, `Snapmaker Orca`, più qualsiasi strumento utile approvato dall'utente (es. `Blender` headless `bpy`, PyTorch, `nvdiffrast`, solver di ottimizzazione geometrica).
   - Dove una forma è analitica, simmetrica, tornita, meccanica o sottile (es. basamenti, filetti, incastri, cornici, ali sottili), la geometria procedurale/matematica batte qualunque rete voxel.
3. **Qualità Grandiosa prima della Velocità:**
   - Non tagliare risoluzione, step, viste o stadi di raffinazione per risparmiare minuti. Una pipeline da 30–90 minuti che arriva a `9,5–10/10` vale infinitamente più di una generazione da 3 minuti a `6/10`.
4. **Onestà Visiva e Controlli Deterministici:**
   - Mai valutare alta una mesh basandosi solo su `watertight: true` o sulla levigatezza superficiale.
   - Giudica sempre **tutte e 7 le viste** (`iso`, `front`, `right`, `rear`, `left`, `top`, `bottom`) fianco a fianco con i riferimenti, verifica `u1 dfam` (`bed_contact_area_mm2`, `min_wall_mm`, `watertight`, `fits_safe_bed`), e controlla lo slicing reale (`u1 slice` + `u1 check-gcode`).

---

## 3. Laboratorio Verificato (Base Disponibile sul PC di Test)

Esegui sempre `python scripts/u1 doctor` all'inizio sessione per leggere lo stato live della macchina corrente. Configurazione già collaudata sul nodo GPU di riferimento:

| Risorsa | Stato verificato | Note operative |
| --- | --- | --- |
| **GPU & CUDA** | `RTX 3090 24 GB VRAM` · Driver `610.88` · CUDA Toolkit `13.5` (`nvcc`) | Spazio sufficiente per `1536`, PyTorch nativo e kernel CUDA custom (`SM 86`) |
| **Motori AI 3D locali (`trellis-cli` `6b9d57fb`)** | `TRELLIS.2` (SV + MV `--view PATH:AZ:EL`), `Pixal3D` (`1024`/`1536`, `--fov`), `Direct3D-V3` (`1024`, pure & `--coarse-mesh`), `BiRefNet --bg-only` | `post-replay.exe` per QEM GPU via OBJ; tetto `ggml` `--d3d-max-tokens < 65535` (non presente in PyTorch nativo) |
| **CAD & Mesh CPU (`u1`)** | `OpenSCAD`, `build123d`, `trimesh`, `manifold3d`, `u1 mesh solidify --level-tilt`, `u1 preview`, `u1 dfam`, `u1 handoff` | Controlli deterministici e solidificazione lossless già integrati nella CLI |
| **Slicer & Verifica G-code** | `Snapmaker Orca 2.4.2` + profili flattened U1 + `u1 slice` + `u1 check-gcode` + `u1 compare-slices` | Riproducibilità `.3mf` verificata su Snapmaker U1 |
| **Strumenti espandibili (su consenso)** | `Blender` headless (`bpy`), ambiente PyTorch/CUDA (`nvdiffrast`, `StableNormal`, `Hi3DGen`, `2DGS`/`NeuS2`, ecc.), API cloud opt-in (`Rodin` / `fal-meshy` / altri) | Da installare/attivare solo dopo verifica su docs ufficiali e consenso esplicito |

---

## 4. Fatti Verificati sul Campo (Benchmark `donna_nera_oro`)

### Asset di riferimento tracciati in questo branch (subito pronti dopo `git pull`)

| Asset | Percorso | Contenuto |
| --- | --- | --- |
| **Tavola comparativa foto reali** | [`CONFRONTO_ORIG_LOCALE_VS_RODIN.png`](../models/donna_nera_oro/CONFRONTO_ORIG_LOCALE_VS_RODIN.png) | Foto originali vs `Rodin MCP (10/10)` vs `Pixal3D 1536 FLAT` vs `TRELLIS.2 MV4 1024` vs `MV4 → Direct3D-V3 1024 cfg=5` |
| **Tavola comparativa render clay** | [`CONFRONTO_LOCALE_VS_RODIN.png`](../models/donna_nera_oro/CONFRONTO_LOCALE_VS_RODIN.png) | Ref Argilla vs `TRELLIS.2 MV3` vs `GPU InvRender v4` vs `MV4→D3DV3 1024` vs `Pixal3D 1536 F30 SOLID` vs `Rodin MV (~9/10)` vs `Rodin Orig MCP (10/10)` |
| **4 foto reali originali (Nero & Oro)** | [`models/donna_nera_oro/input_orig/`](../models/donna_nera_oro/input_orig/) | `v1` (`0°`), `02_retro` (`~72–75°` destra!), `01_lato` (`180°` retro!), `03_profilo` (`~265°` sinistra), tutte `EL ≈ +12°` |
| **8 viste clay 360°** | [`input_clean/`](../models/donna_nera_oro/input_clean/) · [`input_butterflies/`](../models/donna_nera_oro/input_butterflies/) | Set pulito e set con 5 farfalle (`front`, `right`, `back`, `left`) |
| **Target cloud di riferimento** | [`rodin_orig_mcp/`](../models/donna_nera_oro/rodin_orig_mcp/) · [`rodin_mv/`](../models/donna_nera_oro/rodin_mv/) | `part.3mf` (150 mm watertight) + 7 preview PNG di riferimento (`10/10` e `~9/10`) |
| **Diario completo esperimenti** | [`PIANO_DONNA_NERA_ORO.md`](../models/donna_nera_oro/PIANO_DONNA_NERA_ORO.md) | Registro integrale Sessioni 1–3, metriche, errori passati e bug già risolti |

### Diagnosi verificata: perché i test locali one-shot (`≤ 6,5/10`) finora perdono contro `Rodin Orig MCP` (`10/10`)

1. **Separazione delle frequenze:** su `Rodin Orig MCP` la pelle (viso, collo, petto) è liscia come porcellana mentre nello stesso istante palpebre, labbra, ciocche e modanature tornite del basamento sono incise a lama. I test locali mostrano il compromesso opposto: `TRELLIS.2 MV4` resta morbido/gommoso su tutto, mentre `MV4 → Direct3D-V3` recupera le 5 farfalle e incide i capelli ma sporca guance/pelle con ondulazioni e irrigidisce i lineamenti.
2. **Prior anatomico/scultoreo su volti hero:** i modelli cloud proprietari di grande scala hanno un prior anatomico molto più forte dei checkpoint open 4–5B quantizzati su 24 GB (sanno modellare una palpebra chiusa o una modanatura circolare senza "indovinarla" dai voxel).
3. **Tolleranza agli angoli non ortogonali (`DESTRA ~72–75°`):** Rodin accetta foto da angoli arbitrari; i multiview open-source si aspettano passi rigidi a `90°` esatti e impastano profilo, naso e labbra appena una vista devia di `~15°`.
4. **Errori di configurazione e input grezzi nei primi test:**
   - `Pixal3D` è stato provato **solo a 1 foto** (fronte molto pulito vicino a Rodin, ma chignon/retro allucinati).
   - `Direct3D-V3` è rimasto fermo a **`1024` con `cfg=5.0`** (che tende a "friggere" la pelle generando micro-rughe) senza spingere lo stadio `1536`, e sulle foto reali ha **scolpito letteralmente in 3D le righe dei layer FDM** presenti nell'originale non de-righato.
   - `TRELLIS.2` e `Pixal3D` hanno girato ai default veloci (`12` step, `blend-temp 2.0`).
5. **Risoluzione dispersa e limiti dei voxel su parti sottili/tornite:** dedicare un'unica griglia voxel a tutto il busto lascia troppi pochi voxel su palpebre/labbra e degrada sia il basamento circolare tornito sia le farfalle sottili.

---

## 5. Frontiere Aperte & Ipotesi di Ricerca *(NON prescrittive — verificare su docs ufficiali)*

> **Separazione realtà vs ipotesi (ProjectLearns):** tutte le piste qui sotto sono **ipotesi di lavoro aperte**, raccolte dal confronto tecnico dopo le Sessioni 1–3. **Nessun nome di checkpoint, versione o flag citato qui va dato per scontato:** va prima verificato su repository/documentazione ufficiale aggiornata, e l'agente è completamente libero di proporre architetture migliori.

### A. I 3 margini locali immediati ancora non spinti al limite *(da verificare)*

1. **Pixal3D Multi-View + viste rigide a `90°` esatti:** verificare nei repo ufficiali di `Pixal3D` / `trellis.cpp` l'esistenza, lo stato e la licenza di checkpoint multiview nativi *(ipotesi citata in analisi: `pixal3d_multiview_int8_convrot` o successivi)* e testarli con **4 viste ortogonali reali a `90°`** (eliminando la deviazione `~75°` che sporca il profilo).
2. **Direct3D-V3 a `1536` con `start_from=1024`, `cfg` moderato e normal map:** verificare nella documentazione ufficiale di `Direct3D-V3` (incluse eventuali release `1.1` e la pipeline Python/PyTorch nativa su 24 GB senza limite `ggml` `65535`):
   - partire dallo stadio `1024 → 1536` (`start_from=1024`) anziché ri-voxelizzare da `512` (preserva i lineamenti della mesh base);
   - abbassare e differenziare `cfg` (ipotesi: `3.5–4.0` su `1024` e `3.0–3.5` su `1536`, invece di `5.0`);
   - condizionare con **normal map pulite** estratte da modelli dedicati *(verificare stato aggiornato di `StableNormal`, `Lotus-2`, `Qwen-Image` / normal estimators correnti)* e foto **de-righate** (FFT anti-layer-line).
3. **Catena combinata + nuovi motori open-weights UE-compliant:** es. `Pixal3D MV (90°)` → `Direct3D-V3 1536 (cfg 3.0–4.0, normal map)` → rifinitura selettiva, oltre a valutare motori normal-bridged/surface-first aggiornati (`Hi3DGen`, `TripoSG`, `Step1X-3D`, `Direct3D-S2`, `CraftsMan3D`, ecc. — sempre con check licenza UE).

### B. 4 Potenziamenti Architetturali Compositi (da "One-Shot" a "Regia Multi-Stadio")

| Limite osservato | Causa radice | Architettura composita da esplorare |
| --- | --- | --- |
| **Pelle rugosa / zigomi sporchi** | Stesso peso di ottimizzazione/dettaglio su pelle e capelli; `cfg` troppo alto | **Separazione delle frequenze con maschere semantiche:** segmentare zone lisce (`pelle/collo/petto`) vs alta frequenza (`capelli/foglie/farfalle`), proiettare la maschera sui vertici e combinare $M_{\text{out}} = M_{\text{smooth}} + w(v)\cdot(M_{\text{detail}} - \operatorname{Smooth}(M_{\text{detail}}))$ (peso `0.1–0.2` su pelle, `1.0` su dettagli) — oppure regolarizzazione Laplaciana/Taubin spazialmente variabile per vertice dentro GPU InvRender. |
| **Profilo / naso impastati** | Viste di partenza non ortogonali (`~75°`) + fusioni inconsistenti o ri-voxelizzazione a `512` | **Loop chiuso `3D → 2D → 3D` sulle Normal Map** *(stile `MeshRefiner` — verificare letteratura/repo)*: renderizzare `8–16` viste orbitali 100% geometricamente coerenti dalla migliore mesh di volumi (normal + depth + clay) → raffinare in 2D le normal map/clay vincolati dalla depth → ri-ottimizzare i vertici 3D contro le nuove normali (GPU InvRender CUDA o Direct3D-V3). |
| **Palpebre e labbra meno incise di Rodin** | Troppi pochi voxel dedicati al solo viso nel volume globale | **Crop & Graft (ROI ad alta risoluzione):** ritagliare il solo volto/testa, dedicare l'intera griglia `1024–1536³` solo a quel volume, riallineare con ICP e fondere localmente sul busto con blending morbido su collo/attaccatura. |
| **Basamento irregolare / farfalle fuse male** | I generatori voxel soffrono simmetrie tornite e geometrie sottili | **Scomposizione ibrida procedurale (dove agente + matematica battono il cloud):** tagliare il basamento e generarlo come superficie di rivoluzione esatta al decimo di mm in CAD/`Blender` (`Screw` dal profilo 2D); generare elementi sottili/staccati (farfalle, ali, fregi) come mesh dedicate/heightmap con spessore garantito `≥ 0,8–1,2 mm` e fonderli o stamparli separati. |

- **Ruolo dell'Agente VLM — "Regista", non "scultore col pennello":** delegare a un VLM il movimento manuale dei pennelli in Blender su 1–4M di triangoli *(approcci stile ViSculpt)* ha senso al più per correzioni macro, ma non ha la precisione motoria per lisciare uno zigomo senza deformare una palpebra. L'agente rende al massimo come **Regista**: confronta i render contro i riferimenti, classifica ogni difetto e orchestra il modulo matematico/AI/procedurale corretto in loop chiuso.

### C. Il Ponte "Da Descrizione / Render 2D Pazzeschi → 3D Stampabile Pazzesco"

Domanda aperta centrale per Astra: **come trasformare la straordinaria capacità dei modelli frontier di generare render 2D perfetti e codice matematico rigoroso in oggetti 3D stampabili di pari livello?**
- *Pista 1 — Regia 2D controllata geometricamente:* generare viste **rigorosamente ortografiche/calibrate a passi fissi** (`4` viste a `90°` oppure `12–24` viste orbitali + anello superiore) in clay neutro opaco senza ombre dure né riflessi, accompagnate da normal/depth map coerenti → ricostruzione 3D (motori multiview, `2DGS`/`NeuS2`/`GeoNeuS` o loop `3D→2D→3D`).
- *Pista 2 — Architettura nativa CAD / Matematica + Organico:* progettare l'ossatura strutturale, le tolleranze meccaniche, le superfici analitiche e gli incastri in codice puro (`build123d` / `OpenSCAD` / `Blender bpy` / SDF / NURBS) e innestare solo dove serve moduli scultorei ad alta frequenza.
- *Pista 3 — Strategia Ibrida Locale + Cloud (confronto oggettivo):* misurare onestamente dove il locale composito su 24 GB chiude il gap e dove invece conviene la strategia ibrida (locale per concept, preparazione ortogonale, parti procedurali/CAD, editing chirurgico, DfAM e slicing; cloud frontier opt-in come Rodin ~0,20–0,50 USD solo sul passaggio hero organico, dietro consenso esplicito per job).

### D. Asse "Modifiche Chirurgiche a File 3D Esistenti (da Testo o Immagini Esplicative)"

Definire e prototipare una pipeline robusta per modificare mesh o CAD esistenti:
1. **Ispezione & mappatura:** `u1 mesh inspect` + `u1 preview` (7 viste) + overlay rispetto alle immagini esplicative dell'utente.
2. **Scelta del bisturi matematico giusto:**
   - Modifica dimensionale/funzionale (fori, sedi, basi, supporti, raccordi, scritte) → operando CAD parametrico (`build123d`/`OpenSCAD`) nello stesso sistema di coordinate + booleana `manifold3d`.
   - Sostituzione/aggiunta di dettagli localizzati su mesh organiche → **Crop & Graft**, maschere semantiche, `Blender bpy` headless (modificatori booleani/remesh locale/proiezione/displacement da heightmap) o frequency-split blending.
3. **Verifica obbligatoria prima/dopo:** render comparativo allineato sulla stessa camera (*overlay diff*), controllo preservazione zone non richieste (zero degrado collaterale) e `u1 dfam` verde.

---

## 6. Protocollo di Sperimentazione & Regole di Promozione su `main`

1. **Un'ipotesi chiara per esperimento:** salva ogni prova in una directory dedicata (ignorata da Git sotto `models/<caso>/run_*`), annota i parametri esatti, il link alla doc ufficiale verificata, tempi, metriche `dfam` e giudizio visivo onesto sulle 7 viste.
2. **Aggiorna il sapere man mano (ProjectLearns):** ogni scoperta verificata o vicolo cieco confermato va registrato qui (se generale) o nel caso studio di appartenenza; solo le regole durevoli che cambiano il modo di lavorare futuro vanno promosse in forma breve in [`AGENTS.md`](../AGENTS.md) e [`docs/KNOWLEDGE.md`](KNOWLEDGE.md).
3. **Criterio di merge su `main`:** si fa merge verso `main` solo quando una nuova pipeline supera nettamente la baseline precedente su prove reali, è incapsulata in codice/skill testati (`pytest` verde) e approvata dall'utente — mantenendo esclusi dal merge pubblico i file privati/caso-studio di `models/donna_nera_oro/` salvo diversa indicazione esplicita.
