# Piano Operativo — Scultura Donna Nera e Oro (15 cm) su RTX 3090 + Snapmaker U1

Piano passo-passo verificato sulle documentazioni ufficiali (**Microsoft TRELLIS.2-4B**, **`pwilkin/trellis.cpp`**, **Snapmaker U1**, **Snapmaker Orca**) e allineato alla repo `snapmaker_AI_Agent` (`feature/artwork-pipeline`).

> **Come avviare l'agente stasera sulla RTX 3090:**
> Dopo `git pull`, chiedi al tuo agente:
> *"Leggi `AGENTS.md`, `PROJECT_INDEX.md` e `models/donna_nera_oro/PIANO_DONNA_NERA_ORO.md`. Verifica il PC (`u1 doctor` e `u1 route photo --views 3 --need-slice`), dimmi cosa manca prima di installare qualsiasi cosa e guidami fino al `.3mf` definitivo ad altissima qualità."*

> **Hub di ricerca aperto (per Astra / agenti frontier):** per il quadro trasversale su tutti e 3 i flussi (descrizioni → 3D, immagini → 3D, modifiche a file esistenti) e le ipotesi aperte da verificare su documentazione ufficiale, parti da [`docs/PIPELINE_RND.md`](../../docs/PIPELINE_RND.md). Questo documento conserva invece **integralmente** lo storico dei test e degli errori del benchmark `donna_nera_oro` per non ripetere vicoli ciechi.

> **Nota Git temporanea:** su questo branch (`feature/artwork-pipeline`) sono tracciati i 4 input originali (`input_orig/*.jpg`), gli 8 input clay (`input_clean/`, `input_butterflies/`), le 2 tavole comparative (`CONFRONTO_ORIG_LOCALE_VS_RODIN.png`, `CONFRONTO_LOCALE_VS_RODIN.png`), i 2 target Rodin (`rodin_orig_mcp/`, `rodin_mv/`) e questo piano, così da averli subito con `git pull` su qualsiasi PC di ricerca. Le cartelle `run_*`, `input_orig/cutouts/`, i `.glb`, `.stl`, `.3mf` e `.gcode` generati restano esclusi da `.gitignore`. Prima di un eventuale merge su `main`, escludere `models/donna_nera_oro/` dal merge pubblico per mantenere `main` privo di casi personali.

---

## Diario di Collaudo & Lezioni Apprese — Sessione 1 (2026-12-17, RTX 3090)

### 1. Ambiente verificato (100% operativo)
- **GPU:** NVIDIA GeForce RTX 3090 24 GB VRAM (driver `610.88`), CUDA Toolkit `13.5` (`V13.5.79`), VS 2022 BuildTools `17.14.47`.
- **Binari & pesi:** `trellis-cli.exe` multi-view (`6b9d57fb`, SM 86, `--view`, `--dump-post`), 7 GGUF `b351a711f70f` (10,35 GB), Snapmaker Orca v2.4.2 (`snapmaker-orca.exe`), profili flattened Snapmaker U1.

### 2. Risultati reali Marcia 1 — Single-View (`seed 42`, `150 mm`, `--keep-parts`)

| Run | Risoluzione | Tempo GPU (`trellis-cli`) | Tempo totale (`u1 photo`) | Facce raw DC → STL finale | `edge_p99` | Esito visivo & note |
| --- | --- | --- | --- | --- | --- | --- |
| `run_SV_bf_512` | `512` | `49,6 s` | `110,2 s` | `4,91M → 1,53M` | — | Silhouette base riconoscibile; retro/calotta inventati; incavo alla base con `--cut-mm 0.6` (`min_wall` a `Z=0`). |
| `run_SV_bf_1024_s42` | `1024` | `~160 s` | `249,3 s` | `19,52M → 1,32M` | `2,77 mm` | Più nitido ma **5ª farfalla sul petto quasi scomparsa**; calotta superiore "calva" dietro l'onda frontale; pelle sfaccettata. |
| `run_SV_bf_1536_s42` | `1536` | `541,5 s` (`40.560` tok) | `~10 min` | `45,31M → 1,69M` | `2,66 mm` | Nessun OOM; tutte e **5 le farfalle** presenti con nervature, ma volto/collo/anatomia completamente diversi e pelle sfaccettata. |
| `run_SV_clean_1024_s42` | `1024` | `143,0 s` (`13.009` tok) | `~3,5 min` | `15,16M → 1,00M` | `2,86 mm` | Niente calotta "calva", ma stessa deriva di identità facciale e pelle sfaccettata. |
| `run_SV_clean_1536_s42` | `1536` | `359,7 s` (`31.196` tok) | `~7 min` | `34,22M → 1,01M` | `2,91 mm` | Nessun OOM; identità del volto e direzione del collo comunque lontane dal riferimento. |

### 3. Verdetto estetico onesto: **4 / 10 (FALLIMENTO SU SOMIGLIANZA RITRATTO)**
- Giudizio dell'utente sulle preview Single-View: *"sembra una persona diversa. La direzione del collo è diversa. Le labbra, il seno, gli occhi... tutto diverso... solo vagamente la forma ci sta."*
- **4 cause radice individuate:**
  1. **Limite strutturale di TRELLIS.2 Single-View sui ritratti:** condiziona solo su token semantici **DINOv3** (nessuna proiezione pixel view-aligned) e senza viste laterali re-immagina volto, naso, labbra, palpebre, inclinazione del collo e proporzioni del décolleté.
  2. **Sfaccettatura della pelle da `manifold3d.simplify()` (`edge_p99 = 2,7–2,9 mm`):** errore nostro nel post-processing rapido in `trellis.py` — `manifold3d.simplify` è un edge-collapse greedy non curvatura-pesato che trasforma fronte/guance/spalle in faccette piatte da ~3 mm. Va sostituito con la **QEM nativa C++ (`trellis::decimate_qem` / target `post-replay`)**.
  3. **Blur di `0,30 mm` da `--band` auto (`2` a `1024`, `3` a `1536`):** `trellis-cli` imposta `eps = 0,001965` identico al `512` per evitare speckle PBR (che non usiamo), smussando palpebre, labbra, rose e ali → nei prossimi test forzare **`--band 1`**.
  4. **Marcia 2 `--multiview` (`MV3` / `MV4`) non ancora eseguita:** tutti e 5 i run sopra usavano 1 sola vista frontale.

### 4. Bug infrastrutturali risolti nel toolkit durante questa sessione
- `trellis-cli --no-texture` saltava il remesh C++ producendo 157.532 frammenti non-watertight → agganciato `--dump-post` (`remesh_narrow_band_dc`) + rimozione micro-bolle interne (`volume <= 0`) + separazione micrometrica pinch-edge per round-trip float32 STL (`trellis.py` + `mesh.py`).
- Guard watertight in `mesh.py:_bodies` per impedire che la rimozione di 1 triangolo sliver buchi una mesh densa già chiusa.
- Rilevamento automatico `snapmaker-orca.exe` (`bootstrap.py`, `paths.py`) e iniezione automatica CUDA PATH da registro Windows (`trellis.runtime_env`).

### 5. Follow-up Strada 1 — Test Marcia 2 `--multiview` (`MV4` & `MV3` a `1024`) + `--band 1` + tolleranza `0.0001` (2026-12-17)

Applicati **`--band 1`** (`eps = 0,0009794`, 2× più inciso rispetto a `0,001965`), tolleranza **`0.0001`** (`0,015 mm` a 150 mm, eliminando le faccette da 2,9 mm sulla pelle) e **condizionamento multi-vista reale (`MV4` 4 viste e `MV3` 3 viste)**:

| Run | Viste | Tempo GPU | Tempo totale | Triangoli STL | `edge_p50 / p95 / p99` | Esito visivo & difetti rilevati dall'utente |
| --- | --- | --- | --- | --- | --- | --- |
| **`run_MV4_bf_1024_s42`** | 4 (`0°/90°/180°/270°`) | `323,9 s` (`5m24s`) | `484,6 s` (`8m05s`) | `4,36M` (`8` corpi: `body_01` 218 MB + 7 micro-schegge) | **`0,174 / 0,749 / 1,367 mm`** | Pelle liscia (zero faccette), retro fedele a `back.jpg`, 5/5 farfalle presenti; ma palpebre marcate, orecchio coperto, **identità facciale e anatomia ancora lontane dall'originale**, e **fondo cavo da busto in ceramica** (`bed_contact_area_mm2 = 47,1 mm²`). |
| **`run_MV3_bf_1024_s42`** | 3 (`0°/90°/180°`) | `275,8 s` (`4m36s`) | `410,4 s` (`6m50s`) | `4,73M` (`1` corpo) | **`0,174 / 0,741 / 1,338 mm`** | Migliore superficie/retro rispetto a SV, ma **voto utente reale: `5 / 10`** (ben sotto la soglia minima `8 / 10`) e 2/5 farfalle perse (spalla destra e petto basso). |

#### Verdetto reale utente dopo Strada 1 (`run_MV3_bf_1024_s42`): **`5 / 10`** *(soglia minima accettabile: **`≥ 8 / 10`**)*
- **Valutazione esplicita dell'utente:** *"con `run_MV3_bf_1024_s42` siamo a un 5 su 10... dobbiamo arrivare almeno a 8 su 10 per stare nella decenza... L'obiettivo dell'11 su 10 mi sembra veramente irrealizzabile dopo questa sera."*
- **Errori puntuali ancora irrisolti rispetto agli originali (anche con Multi-View):**
  1. **Identità del volto:** la superficie ora è tecnicamente decente/liscia, **ma resta comunque un'altra ragazza** — il condizionamento semantico DINOv3 di TRELLIS.2 continua a re-immaginare i lineamenti invece di preservare l'identità esatta di `front.jpg`.
  2. **Scollamento / anatomia del seno:** il seno alla sua sinistra dovrebbe risultare quasi tutto scoperto fino a intravedere parte del capezzolo / rilievo anatomico, mentre nella ricostruzione il drappeggio copre e altera il taglio del busto.
  3. **Tensione del collo e direzione del mento:** ancora leggermente diverse dall'originale (cambia l'espressività e la postura del ritratto).
  4. **Compromesso farfalle vs volto + fondo cavo:** `MV3` migliora leggermente il volto ma perde 2 farfalle su 5; `MV4` tiene tutte e 5 le farfalle ma peggiora le palpebre e lascia 7 micro-schegge; in entrambi i run `--band 1` multi-vista produce un **fondo cavo** (`47 mm²` di appoggio sul solo anello esterno, da chiudere via booleana prima di qualsiasi stampa).

**Nota tecnica verificata su `post-replay.exe` (MSVC):** il target `post-replay.exe` si compila in ~2 s, ma in upstream `src/post_replay.cpp:206` la somma `fread(&V)+fread(&F)+fread(&Mv)+fread(&res)` ha ordine di valutazione non specificato in C++ e MSVC `/O2` la valuta da destra a sinistra (uscendo silenziosamente con `rc=1` sui file `.post`). Il fallback `manifold3d.simplify(max_ext * 0.0001)` ha comunque dimezzato `edge_p99` (`2,91 → 1,34 mm`) ed eliminato le faccette sulla pelle; il vero collo di bottiglia **non** è più la densità della mesh ma la **fedeltà generativa di TRELLIS.2 su ritratti/anatomia**.

### 6. Temi aperti e piste architetturali per il confronto con Astra (Sessione 2 — obiettivo minimo `≥ 8 / 10`)

Obiettivo condiviso: non accontentarsi di un generatore one-shot DINOv3 a scatola chiusa, ma costruire una **pipeline attiva replicabile** che sfrutti davvero i **24 GB VRAM della RTX 3090** per raggiungere fedeltà scultorea `≥ 8–9 / 10` su ritratti e anatomia.

1. **Stadio A — Motori 3D alternativi NON basati solo su cross-attention DINOv3 (compatibili licenza UE):**
   - **Normal-bridged / surface-first in locale (RTX 3090):** valutare **Hi3DGen** (progettato per geometria ad alta fedeltà tramite *Normal Bridging*: stima prima una normal map ad alta risoluzione e genera la mesh da quella — ideale su render clay grigio opaco dove ogni ombra è pura geometria), oltre a **`--model pixal3d`** (*view-aligned pixel projection*) e **`--model direct3d`** (`Direct3D-V3` sparse surface refinement fino a `1536³`, applicabile anche via `--coarse-mesh` sopra una mesh multi-view; entrambi già presenti nel binario `trellis-cli.exe`, richiedono download pesi con consenso). *(Hunyuan3D 2.0/2.1 resta escluso in UE per restrizione territoriale della licenza Community.)*
   - **Cloud frontier Multi-View (opt-in a pagamento):** benchmark comparativo su **Rodin Gen-2 / Tripo / Meshy v6 Multi-View** (`--engine fal-meshy --allow-paid-cloud`) sugli stessi 4 clay 360° per misurare il tetto attuale di mercato su volto, mento e seno.
2. **Stadio B — Raffinazione Attiva su RTX 3090 (24 GB VRAM):**
   - **Differentiable Inverse Rendering / Normal-Guided Sculpting (PyTorch + `nvdiffrast` / PyTorch3D):** partire dalla migliore mesh 360°, stimare mappe di normali ad alta definizione (`StableNormal` / `Marigold`) sulle 4 viste clay e ottimizzare direttamente i vertici via discesa del gradiente (loss su silhouette + normali + shading clay diffuso + regolarizzazione Laplaciana/ARAP) per vincolare fisicamente volto, inclinazione del mento, tensione del collo e scollatura del seno ai pixel reali.
   - **Alternativa Multi-Vista Densa (12–16 viste orbitali coerenti + ricostruzione neurale):** se il generatore 2D riesce a produrre 12–16 viste coerenti ogni 22–30° (più anello dall'alto), ricostruire la scultura via **2D Gaussian Splatting / NeuS2** (triangolazione geometrica reale, azzerando le allucinazioni sul volto).
3. **Stadio C — Ritocco chirurgico in Blender headless (`bpy`) in loop visivo (`overlay diff`) & preparazione FDM:**
   - Allineamento camera su `front.jpg` / `right.jpg` / `left.jpg` con controllo visivo in trasparenza (*overlay diff*) per rifiniture mirate (angolo testa/mento, scollatura e rilievo anatomico del seno sinistro).
   - Strategia **busto `input_clean` al massimo dettaglio + 5 farfalle dedicate** generate da heightmap/curve ad alta incisione (spessore garantito `≥ 1,0–1,2 mm` per ugello `0,4 mm`, doratura pulita sul tavolo o unione booleana).
   - Chiusura del fondo cavo (`47 mm²`) mediante piedistallo circolare pieno tornito via booleana (`bed_contact_area_mm2 ≥ 3000 mm²`) prima di `.3mf` e slicing Qualità Galleria su Snapmaker U1.
4. *(Solo verifica secondaria)*: eventuale test TRELLIS.2 `MV4`/`MV3` a `1536` + multi-seed (bassa probabilità di superare da solo il muro `8/10` sull'identità facciale DINOv3).

---

## Diario di Collaudo & Breakthrough — Sessione 2 (2026-12-19, RTX 3090 vs Cloud Rodin)

### 1. Riferimenti Cloud acquisiti su questo branch (`rodin_mv` e `rodin_orig_mcp`)
- **`rodin_mv/` (`~9 / 10`):** generato su Rodin Gen-2.5 Multi-View dai 4 clay `input_butterflies/` (`part.3mf` 150 mm, ~998K triangoli, farfalla saldata, base piatta).
- **`rodin_orig_mcp/` (`10 / 10`):** generato su Rodin MCP direttamente dalle foto originali nero-oro (`part.3mf` 150 mm, ~13,0 MB, corpo unico watertight, base piatta, massima fedeltà anatomica e facciale).

### 2. Showdown Locale completo su RTX 3090 (solo pesi aperti conformi UE — zero Hunyuan3D)

Scaricati e verificati via SHA-256 in `.venv-ai3d/weights/b351a711f70f/` i 4 GGUF di **Pixal3D** (`vegax87/Pixal3D`, 8,24 GB — proiezione pixel *view-aligned*) e i 4 GGUF di **Direct3D-V3** (`ilintar/direct3d-v3-gguf`, MIT, 10,81 GB — *sparse surface refinement*). Compilato inoltre un renderer differenziabile nativo CUDA SM 86 (`invrender_cuda.cu`, flat-face normals + SSAO + LargeSteps PCG) per testare la raffinazione attiva da pixel.

| Run locale (RTX 3090) | Motore / Config | Tempo | Triangoli / Volume / Base | Voto & esito visivo onesto |
| --- | --- | --- | --- | --- |
| `run_PIXAL3D_bf_1024_s42` | Pixal3D `1024`, `--fov 49.13` | `5,2 min` | `4,30M` · `wt=True` | Salta subito sopra TRELLIS.2 su volto/seno, ma 3/5 farfalle e frame `.post` Y-up ruotato (bug individuato e corretto!). |
| `run_PIXAL3D_bf_1536_upright` | Pixal3D `1536`, `--fov 49.13`, fix Y-up | `9,3 min` | `5,54M` · `16,6 cm³` (cavo) · `bed 22,7 mm²` | **5/5 farfalle**, pelle di porcellana, volto molto vicino a `rodin_mv`; base inclinata `~4–5°` dal FoV default `49.13°` e guscio sottile cavo (`~0,3 mm`). |
| **`run_PIXAL3D_bf_1536_fov30_SOLID`** *(miglior clay Sessione 2)* | **Pixal3D `1536`, `--fov 30`, `--band 1` + solidificazione lossless** | **`10,5 min` GPU + `65 s` CPU** | **`6,23M` · `248,6 cm³` · `bed 1.801 mm²` · `wt=True` · `edge p50/p95/p99 = 0,145/0,682/1,233 mm`** | **Superiore a TRELLIS.2 sul fronte clay** (volto/labbra/seno/capelli vicini a `rodin_mv`), base piatta a `0,0°`, 4/5 farfalle; **verdetto utente complessivo locale: `≤ 6,5 / 10`** (ancora lontano dal `10 / 10` 360° di `rodin_orig_mcp`). |
| **`run_PIXAL3D_bf_1536_fov30_QEM12M`** *(PRINT-READY CLI)* | **`u1 mesh solidify --target-faces 1200000 --height-mm 150` (solidificazione + GPU QEM `post-replay` + re-seat base)** | **`104 s` totali (QEM GPU `3,0 s`)** | **`1,15M` (`part.3mf` `13,82 MB`) · `248,6 cm³` · `bed 1.825,9 mm²` · `wt=True`** | Validazione tecnica della pipeline CLI (`6,23M → 1,15M` senza perdita rispetto al `6,23M`, peso `.3mf` identico a Rodin); qualità scultorea identica al run sopra (`≤ 6,5 / 10` nel complesso 360°). |
| `run_D3DV3_bf_1024_s42` | Direct3D-V3 puro `1024³`, `cfg=7.0`, `10 step`, `max_tokens=56000` | `11,9 min` | `9,75M` (sparse MC) | **5/5 farfalle affilatissime** e base piana solida, ma micro-rugosità/grinze visibili su guance e petto. |
| `run_COMBO_MV4_D3DV3_1024` | **MV4 (4 viste) → Direct3D-V3 `1024³` (`--coarse-mesh`, `cfg=5.0`, `14 step`, `56000` tok)** | `13,0 min` | `7,30M` | Miglior tenuta 360° sui clay (5/5 farfalle, profilo destro e taglio braccio corretti, base `0,0°`), ma micro-increspatura residua sulle guance e identità facciale ancora lontana dal `10 / 10`. |
| `run_COMBO_PIXAL3D_D3DV3_1024` | Pixal3D coarse → Direct3D-V3 `1024³` (`cfg=5.0`, `14 step`) | `13,5 min` | `8,18M` | Fronte nitido ma artefatti/grumi sui capelli posteriori. |
| `run_INVRENDER_MV4_v1→v4` | Differentiable Inverse Rendering nativo CUDA SM 86 (flat-face + SSAO + LargeSteps PCG) su MV4 QEM `739K` | `~107 s` | `739K` | Migliora il blurry `MV4` clay da `5/10` a ~`6/10` con superficie pulita; applicato sopra `MV4→D3DV3` (`run_ULTIMATE_MV4_D3DV3_INVRENDER`) peggiora il dettaglio nitido per micro-frammenti staccati che distorcono la silhouette chamfer. |

Tavola comparativa visiva Sessione 2 salvata in [CONFRONTO_LOCALE_VS_RODIN.png](CONFRONTO_LOCALE_VS_RODIN.png).

### 3. Perfezionamenti promossi nella CLI `u1` (`src/u1tools/`)
1. **Supporto nativo `--engine pixal3d` e `--engine direct3d`** in `u1 photo`, `u1 route` e `u1 doctor` (`tiers.ai3d_local_pixal3d`, `tiers.ai3d_local_direct3d`), con `--fov`, `--dump-bg` (flag booleano per ispezione maschera BiRefNet), `--coarse-mesh`, `--d3d-steps`, `--d3d-cfg` e tetto sicuro `--d3d-max-tokens 56000` (`< 65.535` CUDA `gridDim`).
2. **Fix nativo frame Y-up per Pixal3D** in `trellis.post_to_glb(..., y_up=True)`.
3. **Solidificazione interna lossless + livellamento SVD 36 settori (`u1 mesh solidify --level-tilt` / `u1 photo --solidify`):** riempie le fette 2D lungo Z, erode il nucleo interno (chiusura per-fetta alla base), livella scatti smartphone inclinati dall'alto tramite piano SVD sul bordo del piedistallo e unisce via `manifold3d` senza toccare i triangoli esterni.
4. **Decimazione GPU/C++ QEM pulita (`--target-faces 1200000`):** usa `post-replay.exe --no-remesh` in modalità OBJ pura `v`/`f` (aggira il bug MSVC sui `.post`), con fallback watertight privo di semplificazione greedy (zero sfaccettature) + riallineamento piano a `Z=0`.

---

## Diario di Collaudo — Sessione 3 (2026-12-19, Foto Originali Nero e Oro vs `rodin_orig_mcp` `10/10`)

### 1. Asset originali recuperati e audit preliminare (`input_orig/`, ora tracciati su `feature/artwork-pipeline`)
Recuperate selettivamente le 4 foto reali (`1200×1600`, RGB, senza EXIF) da `TizianoCarpentieri/ProgettoVendita3D-Media` (`scultura_donna_nera_oro/`).
- **Attenzione — mappatura reale degli angoli vs nomi file (verificata visivamente):**
  - `scultura_donna_nera_oro_v1.jpg` → **FRONTE (`0°`, `EL ≈ +12°`)** (smartphone ravvicinato leggermente dall'alto sul tavolo).
  - `02_scultura_donna_nera_oro_retro.jpg` → **DESTRA (`~72°`, `EL ≈ +12°`)** *(il nome file dice "retro" ma è il 3/4 destro con doppia farfalla sulla tempia!)*.
  - `01_scultura_donna_nera_oro_lato.jpg` → **RETRO (`180°`, `EL ≈ +12°`)** *(il nome file dice "lato" ma è il retro completo!)*.
  - `03_scultura_donna_nera_oro_profilo.jpg` → **SINISTRA (`~265°`, `EL ≈ +12°`)**.
- **Audit scontorno (`trellis-cli --bg-only` con BiRefNet 1024 cascade, ~10 s/foto):** tutti e 4 i cutout (`front_0`, `right_90`, `back_180`, `left_270`) sono puliti al 100%, senza ombre del tavolo né aloni della libreria, con tutte le ali dorate e le punte dei capelli intatte.

### 2. Registro completo degli approcci, scelte parametriche e risultati reali (Sessione 3)

| # | Approccio & Run | Scelte parametriche esatte & motivazione | Tempo | Metriche reali | Limiti precisi rilevati rispetto a `rodin_orig_mcp` (`10 / 10`) |
| --- | --- | --- | --- | --- | --- |
| **A1** | **`run_ORIG_PIXAL3D_1536_fov49`** *(grezzo)* | `Pixal3D`, `--res 1536`, `--fov 49.13` (ottica smartphone reale), `--band 1`, `--seed 42`, `--steps 12` (default), `--max-tokens 49152` (default), `level_tilt` v1 (`nz < -0.9`). | `3,5 min` GPU + `1,5 min` CPU | `1,19M` tris · `188 cm³` · `bed 39 mm²` · `leveled 2,85°` | Fronte molto più pulito di TRELLIS.2 (5/5 farfalle, pelle liscia, zero righe FDM), ma `level_tilt` v1 ha recuperato solo `2,85°` sui `~12°` reali dello smartphone lasciando la base inclinata (`39 mm²`). |
| **A2** | **`run_ORIG_PIXAL3D_1536_FLAT`** *(livellato SVD)* | Stesso `raw.glb` di A1 + **livellamento SVD su 36 settori azimutali del bordo piedistallo** (**`12,01°`** esatti!) + `solidify_hollow(cut=1.2)` + GPU QEM `1,2M` + `_reseat_flat_base` + `u1 handoff`. | `+56 s` CPU | `1,17M` tris · `203,6 cm³` · `bed 1.745,4 mm²` · `wt=True` · `part.3mf 14,59 MB` | Base perfettamente piana a `0,0°` e fronte pulito, **ma resta single-view:** nel profilo destro (`right.png`) la farfalla bassa sul petto sporge staccata ~1,5 mm, lo chignon posteriore è più gonfio/diverso da `01_lato`/`02_retro`, mancano i dettagli laterali delle 2 farfalle sovrapposte sulla tempia destra, e la finezza scultorea complessiva a 360° resta ben sotto `rodin_orig_mcp`. |
| **A3** | **`run_ORIG_PIXAL3D_1536_fov35`** | `Pixal3D`, `--res 1536`, `--fov 35` (test prospettiva più stretta), `--band 1`, `--steps 12`, `--solidify --level-tilt --target-faces 1200000`. | `5,3 min` | `1,14M` tris · `135,7 cm³` · `bed 31,4 mm²` · `leveled 8,0°` | Peggiore di `fov 49.13`: perde la farfalla centrale sui capelli (4/5), schiaccia il volume e conferma che `--fov 35` non corrisponde all'ottica dello smartphone. |
| **B** | **`run_ORIG_TRELLIS2_MV4_1024`** | `TRELLIS.2` 4 viste con **azimuth + elevazione calibrati (`0:12 / 72:12 / 180:12 / 265:12`)**, `--res 1024` (NON `1536`), `--steps 12`, `--blend-temp 2.0` (default), `--band 1`, `--solidify --level-tilt --target-faces 1200000`. | `2,9 min` GPU + `1,3 min` CPU | `1,16M` tris · `bed 1.735 mm²` · `leveled 1,12°` · `wt=True` | L'elevazione `:12` annulla quasi del tutto l'inclinazione (`1,12°`) e il profilo destro/retro 360° ricalca bene le foto originali; **tuttavia** sul fronte DINOv3 ammorbidisce viso/labbra, il blending `blend-temp 2.0` lascia un leggero sdoppiamento sulla guancia destra, resta un piccolo incavo in cima alla calotta posteriore e il volume solidificato interno (`41 cm³`) rivela una cavità superiore non raggiunta. |
| **C** | **`run_ORIG_COMBO_MV4_D3DV3_1024`** | Coarse mesh da `B` (`MV4`, `1,46M` tris) → **`Direct3D-V3 1024³`** su `front_0_cutout.png` grezzo, `--d3d-cfg 5.0`, `--d3d-steps 14`, `--d3d-max-tokens 56000` (`43.124` token attivi). | `8,6 min` GPU | `5,63M` tris · `wt=False` (seam sparse MC) | **Scoperta chiave:** Direct3D-V3 `1024³` è così letterale ad alta frequenza da aver **scolpito in 3D le righe fisiche dei layer FDM da 0,20 mm** visibili nella foto originale su guance, collo e spalla! Inoltre ha aperto un buco sulla calotta ereditato dal coarse `MV4` cavo e non è stato condizionato sulle viste laterali/retro. |
| **D** | **`run_ORIG_HYBRID_PIXAL3D_REFINE_MV4`** | Voxelizzazione a `1024³` di `A2` (`Pixal3D FLAT`, `6,63M` voxel, `12.890` token, senza `shape_enc.gguf`) → `TRELLIS.2 --refine-mesh` con tutte e 4 le viste (`0:12 / 72:12 / 180:12 / 265:12`), `--res 1024`, `--steps 12`, `--blend-temp 2.0`, `--band 1`. | `3,3 min` GPU + `2,0 min` CPU | `2,22M` tris · `234 cm³` · `bed 1.741 mm²` · `wt=True` | Migliora leggermente la zona della doppia farfalla sulla tempia rispetto a `A2`, ma il passaggio DINOv3 a `1024` / `12` step ammorbidisce labbra, palpebre e farfalle (in più ha esposto il bug del fallback greedy `simplify(0.00015)`, ora rimosso in `trellis.py`). |

Tavola comparativa visiva Sessione 3 salvata in [CONFRONTO_ORIG_LOCALE_VS_RODIN.png](CONFRONTO_ORIG_LOCALE_VS_RODIN.png).

### 3. Verdetto reale dell'utente dopo Sessioni 2 e 3: **`≤ 6,5 / 10` (NON ANCORA VICINO A RODIN — OBIETTIVO `10 / 10`)**
- **Valutazione esplicita dell'utente:** *"Io credo che si debba fare meglio. Non dobbiamo metterci poco tempo a generazione, piuttosto dobbiamo ambire alla perfezione. Tutti i risultati di oggi non si avvicinano a Rodin. La pipeline per ogni approccio va affinata per portarla al massimo. Si può e si deve fare meglio. Non abbiamo superato il 6,5 su 10 in locale ancora. Voglio un 10."*
- **Autocritica tecnica (perché oggi siamo rimasti a `≤ 6,5 / 10`):**
  1. **Abbiamo usato parametri di default "veloci" invece di spremere ogni motore al 100%:** `12` step di flow matching su Pixal3D e TRELLIS.2, `14` step su Direct3D-V3, `1024` invece di `1536` sul multi-vista, 1 solo seed (`42`), nessuna calibrazione fine di `--blend-temp`, `--gss`/`--gsh`, `--max-tokens` o degli angoli esatti `AZ:EL` per ciascuna foto.
  2. **Input fotografico non pre-trattato per il 3D:** le foto reali mostrano una stampa FDM nera lucida con **righe di layer orizzontali** e **riflessi speculari**; darle "crude" a un motore ad alta frequenza (`Direct3D-V3`) fa scolpire le righe FDM nella mesh, mentre le ombre nere chiuse tolgono informazione geometrica ai modelli single-view.
  3. **Divario strutturale single-view vs 360° reale:** `Pixal3D` vede solo 1 foto (quindi sbaglia attacco farfalla in profilo, spessore chignon e retro reale); `TRELLIS.2 MV4` vede tutte e 4 le foto ma fonde solo token semantici DINOv3 (perde nitidezza facciale) e soffre la mancanza di viste intermedie e di una vista dall'alto (incavo calotta).
  4. **Nessuna pipeline multi-stadio "senza fretta" ancora eseguita al massimo:** non abbiamo ancora provato né motori *Normal-Bridged* (`Hi3DGen`) né altri motori open-weights UE-compliant ad alta fedeltà, né la triangolazione neurale multi-vista densa (`16–24` viste coerenti + `2DGS`/`NeuS2` + normal maps), né il compositing/sculpting 3D controllato pixel-per-pixel sulle 4 foto.

### 4. Roadmap Sessione 4 — Affinamento a fondo di OGNI approccio per puntare al `10 / 10` (zero vincoli di tempo)

Regola operativa della Sessione 4: **nessun compromesso per risparmiare minuti** (va bene anche un pipeline da 30–90 minuti per pezzo se porta davvero a `9,5–10 / 10` su tutte e 7 le viste).

1. **Stadio 0 — Pre-processing fotografico scientifico (comune a tutti gli approcci):**
   - **De-striping direzionale (FFT / filtro selettivo verticale-frequenza) + attenuazione riflessi speculari** sulle 4 foto originali: elimina le micro-righe orizzontali dei layer FDM preservando al 100% palpebre, labbra, rose, capelli e farfalle.
   - **Stima di Normal Map & Depth Map ad alta risoluzione** (`StableNormal` / `Marigold` / `Lotus` su RTX 3090) per tutte e 4 le viste originali, così i modelli geometrici leggono pura curvatura invece di riflessi del PLA nero.
   - **Calibrazione matematica di camera pose (`AZ`, `EL`, `FoV`)** per ciascuna delle 4 foto tramite allineamento di silhouette (basta stime a occhio!).
2. **Affinamento Approccio A (`Pixal3D 1536`):**
   - Test con `--steps 32–50`, sweep `--gss` / `--gsh` / `--fov` fine (`44–56°`), input de-righato & con recupero ombre calibrato, multi-seed, e verifica dell'eventuale supporto multi-view o patch `trellis.cpp` per condizionare più viste in proiezione pixel.
3. **Affinamento Approccio B (`TRELLIS.2 MV4` spinto al massimo):**
   - Spinta a **`--res 1536`** (con `--max-tokens` al massimo supportato dai 24 GB VRAM), **`--steps 32–50`**, sweep **`--blend-temp 0.4–1.0`** (riduce il ghosting sulle guance dando priorità netta alla vista frontale sul volto!), `AZ:EL` calibrati al grado per ciascuna foto, chiusura preventiva della calotta e multi-seed.
4. **Affinamento Approccio C (`Direct3D-V3` al massimo — senza righe FDM e senza buchi):**
   - Coarse mesh **360°-esatta, già solidificata e chiusa in calotta** (zero buchi sul retro),
   - Input **`front` de-righato/normalizzato** (zero righe layer FDM scolpite su guance/spalla!),
   - **`--d3d-steps 30–50`** + sweep **`--d3d-cfg 3.0–5.0`**, e valutazione di una raffinazione multi-angolo (o patch `trellis.cpp` / `Direct3D-V3` Python PyTorch nativo su RTX 3090 24 GB senza limiti `gridDim` di `ggml` per sbloccare il vero `1536³` completo!).
5. **Affinamento Approccio D (Nuovi motori open-weights conformi UE su RTX 3090 + PyTorch nativo):**
   - **Hi3DGen** (*Normal Bridging* nativo su PyTorch/RTX 3090 — nato per geometria scultorea ad altissima definizione da normal map, immune alle texture/righe del PLA nero!).
   - Valutare **TripoSG / Step1X-3D / Direct3D-S2 / CraftsMan3D / SPAR3D** (verificando sempre la licenza territoriale UE prima di ogni download — Hunyuan3D 2.0/2.1 resta escluso in UE).
6. **Affinamento Approccio E (Ricostruzione multi-vista reale 16–24 viste + Normal-Guided Inverse Rendering / Sculpting controllato):**
   - Generazione controllata di **16–24 viste orbitali coerenti** (incluso anello dall'alto per la calotta!) vincolate alle 4 foto reali → ricostruzione geometrica reale via **2DGS / NeuS2 / GeoNeuS** (zero allucinazioni geometriche!).
   - Raffinazione finale **Normal-Guided Differentiable Sculpting** (con camera PnP esatta + Normal Maps HD da `StableNormal`, solo su mesh base già pulita e senza micro-polveri staccate) + rifinitura chirurgica in **Blender headless (`bpy`)** (saldatura farfalle al busto con spessore stampabile, chiusura base tornita perfetta) con verifica *overlay diff* pixel-per-pixel sulle 4 foto originali.

### 5. Analisi Critica Post-Sessione 3 sulle Tavole Comparative (Confronto Neon — 2026-12-23)

Revisione visiva incrociata di [CONFRONTO_ORIG_LOCALE_VS_RODIN.png](CONFRONTO_ORIG_LOCALE_VS_RODIN.png) e [CONFRONTO_LOCALE_VS_RODIN.png](CONFRONTO_LOCALE_VS_RODIN.png), sintetizzata nel brief aperto [`docs/PIPELINE_RND.md`](../../docs/PIPELINE_RND.md):

1. **Tre motivi strutturali per cui `Rodin Orig MCP (10/10)` vince oggi sui test locali one-shot:**
   - **Separazione delle frequenze:** pelle di viso/collo/petto perfettamente liscia e contemporaneamente palpebre, labbra, ciocche di capelli e modanature tornite tagliate a lama; nei test locali si ha il compromesso opposto (`TRELLIS.2 MV4` morbido ovunque vs `MV4 → Direct3D-V3` che incide farfalle/capelli ma increspa la pelle e irrigidisce i lineamenti).
   - **Prior anatomico da studio sui busti hero:** vantaggio di scala dei modelli proprietari rispetto ai checkpoint 4–5B quantizzati su 24 GB.
   - **Tolleranza agli angoli non ortogonali (`DESTRA ~72–75°`):** Rodin accetta angoli arbitrari, mentre i multivista open-source si aspettano passi rigidi a `90°` esatti e impastano profilo/naso/labbra appena una vista devia di `~15°`.
2. **Tre margini locali non ancora spremuti *(ipotesi da verificare su documentazione ufficiale prima di lanciare)*:**
   - **`Pixal3D` in Multi-View reale** (finora provato solo a 1 foto, dove sul fronte ha la pelle più vicina a Rodin): verificare checkpoint multiview nativo su repo ufficiale (es. ipotesi `pixal3d_multiview_int8_convrot`) con **4 viste rigide a `90°` esatti** (non `~75°`).
   - **`Direct3D-V3` / `1.1` fino a `1536` con `start_from=1024`, `cfg` moderato e normal map:** finora testato solo a `1024` con `cfg=5.0` (che "frigge" la pelle); verificare sui repo ufficiali il salto da `1024 → 1536` senza ri-voxelizzare da `512`, `cfg` differenziato (`3.5–4.0` su `1024`, `3.0–3.5` su `1536`) e condizionamento su normal map pulite.
   - **Catena combinata + rifinitura selettiva** (es. `Pixal3D MV 90° → Direct3D-V3 1536 cfg 3.0–4.0` + smooth selettivo sulla sola pelle).
3. **Quattro potenziamenti architetturali compositi per superare il limite del one-shot:**
   - **Agente VLM come "Regista"** (non scultore col pennello su 1–4M tris): diagnostica dai render e lancia moduli matematici/AI mirati.
   - **Loop chiuso `3D → 2D → 3D` sulle Normal Map** (8–16 viste orbitali 100% coerenti dalla mesh → raffinamento 2D vincolato dalla depth → ri-ottimizzazione GPU InvRender sulle normali o Direct3D-V3).
   - **Separazione delle frequenze con maschere semantiche** (`M_smooth + w(v) * (M_detail - Smooth(M_detail))` con peso `0.1–0.2` su pelle e `1.0` su capelli/farfalle, oppure Laplaciano/Taubin pesato per vertice in InvRender).
   - **Crop & Graft sul volto + Scomposizione ibrida procedurale:** griglia `1024–1536³` dedicata al solo volto (ICP + soft blend), basamento tornito generato esattamente in Blender (`Screw`) / CAD, e farfalle generate come asset sottili dedicati.
   - **Domanda aperta anche sulla strategia ibrida:** confrontare con dati reali fin dove arriva il locale composito rispetto all'uso opt-in di cloud frontier (~0,20–0,50 USD) solo sul passaggio hero organico.

---

## Diario di Collaudo — Prima Sessione del Piano di Miglioramento (2026-12-23, RTX 3090, `fc7b58a`)

Eseguita l'intera **Prima sessione** di [docs/PIANO_MIGLIORIE_3D.md](../../docs/PIANO_MIGLIORIE_3D.md) sul nodo locale RTX 3090 24 GB (driver `610.88`, CUDA `13.5`, Python `3.12.10`, `build123d 0.14.0`, profilo attivo Snapmaker U1 `ugello 0,4 mm`, autonomia `Livello 0`). Scheda locale dettagliata salvata fuori Git in `models/donna_nera_oro/run_prova_20261223_1653/ESITO.md`.

### 1. Verifiche di baseline confermate al millimetro
- **Ambiente & routing:** `u1 doctor` e `u1 route` (`mesh`, `cad`, `photo --engine pixal3d --views 1`) pronti; `trellis-cli` (`6b9d57fb`, `dump_post`, `fov`, `dump_bg`) e tutti i pesi locali presenti.
- **Due riferimenti 3MF verificati via `u1 dfam`:**
  - `rodin_orig_mcp/part.3mf`: `98,455 × 71,194 × 150 mm`, appoggio `2.073,72 mm²`, `watertight: true`, `min_wall_mm = 0,590` a `[-42,797, 8,589, 77,453]` (`ok: false`, atteso sotto soglia `0,8 mm`).
  - `rodin_mv/part.3mf`: `97,222 × 82,604 × 150 mm`, appoggio `2.173,16 mm²`, `watertight: true`, `min_wall_mm = 0,329` a `[37,345, -14,375, 76,912]` (`ok: false`, atteso sotto soglia `0,8 mm`).
- **Prova CAD + riparazione (`examples/hollow_hemisphere.py`):** compilazione + `u1 mesh repair` riuscite (`80,000 × 79,984 × 40,000 mm`, `watertight: true`, `min_wall_mm = 1,599` a `[-37,859, -6,137, 1,586]`, appoggio `393,98 mm²`, cavità ad anello conservata nelle 7 viste, `dfam ok: true` con solo avviso sbalzi).

### 2. Controllo GPU 1-vista (`Pixal3D 1536`, fronte originale `v1.jpg`, SHA-256 `3a6d63d98305…`)
- **Run originale (`run_prova_20261223_1653/pixal_1536/`):** inferenza GPU completata in `221,9 s` (`--fov 49.13 --seed 42 --dump-bg --keep-parts --solidify --level-tilt --target-faces 1200000`), salvando `ai3d/raw_cutout.png` (ritaglio BiRefNet pulito), `ai3d/raw.glb` (`3,26M` tris, `2` shell positive, watertight) e `part.stl` (`1,16M` tris, `199,83 cm³`, watertight, `bed_contact_area_mm2 = 1.644,97 mm²`), ma **`u1 photo` è uscito con codice 1 in `split_bodies`**.
- **Errori DfAM e perdite di fedeltà rispetto alle 4 foto in `input_orig/`:**
  - Ispezione diretta su `part.stl`: `dfam ok: false`, **`thin_wall = 0,171 mm` a `[-23,778, -4,285, 0,956]`** (visibile come sottile fessura/corona perimetrale sul bordo del piedistallo in `part_bottom.png`) e `21.110,5 mm²` di sbalzi.
  - **Fedeltà visiva sulle 7 viste:** sul fronte mancano **2 farfalle su 5** rispetto a `scultura_donna_nera_oro_v1.jpg` (sparite le due farfalle in basso a sinistra), bordo mandibola leggermente sporco, e **profili/retro/chignon allucinati** rispetto a `02_retro`, `01_lato` e `03_profilo` (limite atteso di un'inferenza single-view; le 4 foto originali restano il riferimento vincolante).

### 3. Bug strutturali emersi, risolti e verificati end-to-end
1. **Crash `split_bodies` + 51 shell spurie dopo `solidify_hollow` + QEM:**
   - Diagnosi reale: `solidify_hollow` produceva `22` micro-cubetti voxel galleggianti (`0,61 mm`) da `binary_erosion` e `~20` micro-cavità interne a volume negativo tra guscio DC e nucleo; 3 di queste fallivano il test a singolo vertice `outer.contains(shell.vertices[:1])[0]` in `_bodies()`, diventando falsi corpi autonomi con `volume < 0` e mandando in errore `_solid()` in `split_bodies`.
   - Fix applicati in `src/u1tools/mesh.py`: filtro componenti 3D del `core` in `solidify_hollow` (conserva tutti i nuclei sostanziali anche attraverso colli stretti, eliminando i micro-cubetti da 1–3 voxel), rimozione micro-cavità negative post-solidificazione/QEM (`_strip_internal_voids`), controllo di inclusione multi-punto `_shell_inside_outer` in `_bodies()` (preserva le cavità volute come `hollow_hemisphere.py`), protezione del piano `Z = 0` in `_separate_stl_pinches` (evita che un singolo vertice spostato azzeri `bed_contact_area_mm2`) e gestione sicura delle micro-bolle negative orfane in `split_bodies`.
2. **Discrepanza `--dump-bg` e `--fov`:** in `src/u1tools/photo.py` normalizzato l'output di `trellis-cli` da `ai3d/raw_cutout*.png` a `ai3d/cutout*.png` (senza sovrascrivere file esistenti nei casi multi-cutout) e corretto `--fov` da `vertical` a `horizontal` (allineato a `trellis-cli --help`).
3. **Verifica end-to-end solo post-processing CPU su `raw.glb` (`pixal_1536_postfix/`, `102,15 s`, zero GPU):** `photo.process()` completa senza errori producendo `part.stl` (`1.156.002` tris, `watertight: true`, `199,77 cm³`, `Z = [0,0, 150,0]`, `leveled_deg = 12,93°`, `41` micro-cavità rimosse, `0` shell negative, `3` shell positive senza overlap), `bodies/toolmap.json` (`body_01..03` su `T0` / Toolhead 1), 7 viste in `preview/` e `dfam.json` (`bed_contact_area_mm2 = 1.673,76 mm²`, `ok: false` per pareti sottili reali `0,194 / 0,064 / 0,030 mm`).
4. **Punto aperto separato:** il profilo/corona sottile alla base di `solidify_hollow` (`erode_mm` / `base_disk`, evidenziato dal `thin_wall = 0,171 mm` a `Z = 0,956 mm` pre-fix) resta lasciato invariato per non introdurre variazioni non richieste nel Commit 1 e va affrontato come miglioramento separato dopo `P0`.

---

## Dove dobbiamo arrivare (Obiettivo Finale & Criteri di Successo)

**Traguardo:** produrre una **Scultura Donna Nera e Oro alta `150 mm`** stampata monocolore nero sulla **Snapmaker U1** e dorata a mano sulle farfalle che sia **visivamente uguale o superiore alle foto di riferimento** — sfruttando al massimo i 24 GB della **RTX 3090** (inclusa spinta **`--multiview` a 360°** e test **`1536`**).

Il lavoro è **COMPLETATO** solo quando supera tutti e 4 questi gate oggettivi:

1. **Geometria 3D da scultura (`part.stl`):**
   - Tutte e **7 le preview PNG** (`iso`, `front`, `right`, `rear`, `left`, `top`, `bottom`) approvate a occhio: volto sereno e nitido (palpebre, labbra, naso, orecchio elfico), clavicole lisce, **retro dei capelli fedele a `input_clean/back.jpg`** (non piatto o inventato!), corona di roselline leggibile, 5 farfalle nitide (o integrate o pronte come corpi dedicati).
   - `dfam.json` completamente verde: `watertight: true`, `fits_safe_bed: true`, `bed_contact_area_mm2 ≥ 3000 mm²` (base circolare perfettamente piana), `min_wall_mm ≥ 0,8 mm`.
2. **Massima spinta dell'hardware RTX 3090 (non accontentarsi del primo output):**
   - Confronto reale tra **Marcia 1** (Single-View `1024` / `1536`) e **Marcia 2** (**`--multiview` locale compilato a 3 e 4 viste** a `1024` / `1536`), scegliendo il vincitore oggettivo tra busto con farfalle integrate vs busto pulito + farfalle dedicate.
3. **Slicing "Qualità Galleria" su Snapmaker U1 (`part.3mf` + `.gcode.3mf`):**
   - `u1 check-gcode` verde, PLA Matte Nero su **`T0` (Toolhead 1)**, layer `0,10–0,12 mm` (o adaptive `0,08–0,16 mm`), cucitura sul retro, tree supports calibrati per stacco pulito, confronto tempi/grammi tra varianti approvate via `u1 compare-slices`.
4. **Pezzo fisico finito e dorato a mano:**
   - Superficie pelle/viso più pulita delle foto originali (zero scalini FDM visibili grazie al PLA Matte + layer fine) e 5 farfalle in oro brillante ad alto contrasto.

---

## 0. Inventario Asset Pronti (8/8 — entrambi i set 360° completi, `1024×1024` RGB su `#FFFFFF`)

```text
models/donna_nera_oro/
├── PIANO_DONNA_NERA_ORO.md
├── input_clean/                # Busto pulito SENZA farfalle (set 360° completo)
│   ├── front.jpg               # 0°   — 1024×1024
│   ├── right.jpg               # 90°  — 1024×1024 (camera lato destro osservatore)
│   ├── back.jpg                # 180° — 1024×1024 (retro completo, chignon a dx)
│   └── left.jpg                # 270° — 1024×1024 (lato sinistro, leggero 3/4 ~30°)
└── input_butterflies/          # Busto CON le 5 farfalle scolpite (set 360° completo)
    ├── front.jpg               # 0°   — 1024×1024
    ├── right.jpg               # 90°  — 1024×1024 (tutte e 5 le farfalle coerenti)
    ├── back.jpg                # 180° — 1024×1024 (bordo farfalla alta a sx coerente)
    └── left.jpg                # 270° — 1024×1024 (3 farfalle lato sx perfette)
```

**Verifica convenzione azimuth ufficiale (`pwilkin/trellis.cpp` / `u1 photo`):**
`u1 photo front right back [left]` mappa esattamente `front=0°`, `right=90°` (camera a destra dell'osservatore), `back=180°`, `left=270°` (camera a sinistra dell'osservatore). Entrambi i set (`input_clean/` e `input_butterflies/`) sono allineati al 100% con questo ordine e pixel-locked tra loro.

### Controllo qualità multi-vista già eseguito (cosa controllare nelle preview 3D)
1. **Angolo di `left.jpg` (`270°`) in entrambi i set:** è leggermente ruotata (~30° verso il fronte rispetto a un 270° puro). In più, in `input_butterflies/left.jpg` non sporge il bordo della farfalla sulla spalla opposta (visibile invece in `front.jpg` e `right.jpg`). **Azione:** in `--multiview` confronta sempre **3 viste (`front right back`)** vs **4 viste (`front right back left`)** per verificare se `MV3` tiene più pulita la spalla opposta o se `MV4` vince sulle 3 farfalle del lato sinistro.
2. **Farfalla tempia destra (alta a dx in `front.jpg` / alta a sx in `back.jpg`):** in `front.jpg` sporge di taglio, in `right.jpg` è leggermente più adagiata sui capelli, in `back.jpg` sporge verso l'alto in modo più pronunciato (come nella foto originale). **Azione:** ispeziona con attenzione quella zona su `preview/rear.png` e `preview/right.png` — se il multi-view la impasta o la sdoppia, puoi riprovare `MV3` o fare un singolo re-roll di `back.jpg`/`right.jpg`.

---

## Fase 1 — Preparazione PC con RTX 3090 (verifica + consenso prima di scaricare)

Apri PowerShell nella radice del clone `snapmaker_AI_Agent`:

```powershell
git fetch origin
git checkout feature/artwork-pipeline
git pull
```

1. **Se `.venv` manca ancora sul PC di casa** (setup leggero senza OpenSCAD, visto che lavoriamo su foto/mesh):
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1 --skip-apps --skip-vscode
   ```
2. **Diagnosi completa (include controllo GPU, multi-view e slicer):**
   ```powershell
   python scripts/u1 doctor
   python scripts/u1 route photo --need-slice
   python scripts/u1 route photo --views 3 --need-slice
   ```
3. **Verifiche critiche nel JSON di `u1 doctor`:**
   - `nvidia.devices`: **RTX 3090 (~24576 MiB)** e **driver branch ≥ 580** (richiesto dal runtime precompilato CUDA 13.1 `v0.8.1`). Se `< 580`, aggiorna il driver NVIDIA.
   - `profile.configured`: se `false`, configura la Snapmaker U1 una sola volta:
     ```powershell
     python scripts/u1 discover
     python scripts/u1 init --preset snapmaker-u1 --auto-flatten
     ```
   - `slicers_detected`: se Snapmaker Orca c'è già ma `tiers.slicing` è `false`, esegui `python scripts/u1 profiles sync`. Se manca e vuoi stime CLI, installalo (dopo conferma) con `python scripts/bootstrap.py --skip-openscad --skip-vscode --install-slicer snapmaker-orca`.

---

## Fase 2 — Marcia 1: Baseline Rapida Single-View (10 min, zero compilazione C++)

Prima di compilare il C++ multi-view, scarichiamo i pesi GGUF (~10,35 GB, che poi **vengono riutilizzati senza riscaricarli** anche in Marcia 2!) e creiamo subito la baseline single-view.

```powershell
python scripts/u1 setup-pack ai3d-local --dry-run
# Dopo conferma utente (~11,1 GB totali, ~15 GB liberi su disco):
python scripts/u1 setup-pack ai3d-local
python scripts/u1 doctor
```

1. **Smoke test veloce (`512`, ~10–30 s):**
   ```powershell
   python scripts/u1 photo models/donna_nera_oro/input_butterflies/front.jpg `
     -d models/donna_nera_oro/run_SV_bf_512 --height-mm 150 --resolution 512 --seed 42 --keep-parts
   ```
2. **Test A/B Single-View ad alta definizione (`1024` + spinta `1536`):**
   ```powershell
   # A) Con farfalle (1024 e 1536)
   python scripts/u1 photo models/donna_nera_oro/input_butterflies/front.jpg `
     -d models/donna_nera_oro/run_SV_bf_1024_s42 --height-mm 150 --resolution 1024 --seed 42 --keep-parts
   python scripts/u1 photo models/donna_nera_oro/input_butterflies/front.jpg `
     -d models/donna_nera_oro/run_SV_bf_1536_s42 --height-mm 150 --resolution 1536 --seed 42 --keep-parts

   # B) Busto pulito senza farfalle (1024 e 1536)
   python scripts/u1 photo models/donna_nera_oro/input_clean/front.jpg `
     -d models/donna_nera_oro/run_SV_clean_1024_s42 --height-mm 150 --resolution 1024 --seed 42 --keep-parts
   python scripts/u1 photo models/donna_nera_oro/input_clean/front.jpg `
     -d models/donna_nera_oro/run_SV_clean_1536_s42 --height-mm 150 --resolution 1536 --seed 42 --keep-parts
   ```
*(Annota i tempi e se `1536` entra comodamente nei 24 GB VRAM sulla tua 3090.)*

---

## Fase 3 — Marcia 2: Spinta Massima `--multiview` a 360° sulla RTX 3090 (Target Qualità Top)

Qui spremiamo fino in fondo la tua **RTX 3090** usando tutte le angolazioni reali (`0° / 90° / 180° [/ 270°]`), così **anche il retro dei capelli, lo chignon, i profili e le farfalle laterali sono condizionati dalle immagini vere** invece che inventati da una vista sola.

### Step 3A — Controllo toolchain e build `trellis-cli` multi-view (commit fissato `6b9d57fb`)
Apri una **Developer PowerShell for VS (x64)** (con Visual Studio Desktop C++ / MSVC `cl.exe`, Windows SDK, CUDA Toolkit `nvcc`, `git`, `cmake`, `ninja` nel `PATH`) nella cartella di `snapmaker_AI_Agent`:

```powershell
python scripts/u1 setup-pack ai3d-local --multiview --dry-run
```
- Se `blockers` elenca un tool mancante (es. `ninja`, `cmake`, `nvcc`, `cl`), installa solo quello mancante prima di procedere.
- Quando `blockers` è vuoto (dopo tua conferma — i 10,35 GB di pesi GGUF sono già in cache e **non vengono riscaricati**!):
```powershell
python scripts/u1 setup-pack ai3d-local --multiview
python scripts/u1 doctor
```
Obiettivo: **`tiers.ai3d_local_multiview: true`**.

### Step 3B — Generazioni Multi-View sul set `input_clean` (già pronto a 360°!)
Confronta **3 viste** (`0°/90°/180°`, ortogonalità massima) vs **4 viste** (`0°/90°/180°/270°`), a `1024` e (se VRAM ok) `1536`:

```powershell
# 3 viste pulite (0° / 90° / 180°) — 1024 e 1536
python scripts/u1 photo `
  models/donna_nera_oro/input_clean/front.jpg `
  models/donna_nera_oro/input_clean/right.jpg `
  models/donna_nera_oro/input_clean/back.jpg `
  -d models/donna_nera_oro/run_MV3_clean_1024_s42 --height-mm 150 --resolution 1024 --seed 42 --keep-parts

python scripts/u1 photo `
  models/donna_nera_oro/input_clean/front.jpg `
  models/donna_nera_oro/input_clean/right.jpg `
  models/donna_nera_oro/input_clean/back.jpg `
  -d models/donna_nera_oro/run_MV3_clean_1536_s42 --height-mm 150 --resolution 1536 --seed 42 --keep-parts

# 4 viste pulite (0° / 90° / 180° / 270°) — 1024
python scripts/u1 photo `
  models/donna_nera_oro/input_clean/front.jpg `
  models/donna_nera_oro/input_clean/right.jpg `
  models/donna_nera_oro/input_clean/back.jpg `
  models/donna_nera_oro/input_clean/left.jpg `
  -d models/donna_nera_oro/run_MV4_clean_1024_s42 --height-mm 150 --resolution 1024 --seed 42 --keep-parts
```

### Step 3C — Generazioni Multi-View sul set `input_butterflies` (già pronto a 360°!)
```powershell
# 3 viste CON farfalle (0° / 90° / 180°)
python scripts/u1 photo `
  models/donna_nera_oro/input_butterflies/front.jpg `
  models/donna_nera_oro/input_butterflies/right.jpg `
  models/donna_nera_oro/input_butterflies/back.jpg `
  -d models/donna_nera_oro/run_MV3_bf_1024_s42 --height-mm 150 --resolution 1024 --seed 42 --keep-parts

python scripts/u1 photo `
  models/donna_nera_oro/input_butterflies/front.jpg `
  models/donna_nera_oro/input_butterflies/right.jpg `
  models/donna_nera_oro/input_butterflies/back.jpg `
  -d models/donna_nera_oro/run_MV3_bf_1536_s42 --height-mm 150 --resolution 1536 --seed 42 --keep-parts

# 4 viste CON farfalle (0° / 90° / 180° / 270°)
python scripts/u1 photo `
  models/donna_nera_oro/input_butterflies/front.jpg `
  models/donna_nera_oro/input_butterflies/right.jpg `
  models/donna_nera_oro/input_butterflies/back.jpg `
  models/donna_nera_oro/input_butterflies/left.jpg `
  -d models/donna_nera_oro/run_MV4_bf_1024_s42 --height-mm 150 --resolution 1024 --seed 42 --keep-parts
```

### Step 3D — Multi-seed sul vincitore + eventuale benchmark cloud (solo opt-in)
- Sul formato migliore (es. `MV3` o `MV4` a `1024`/`1536`), lancia **2 seed extra** (`--seed 101`, `--seed 7`) in cartelle distinte: spesso un seed azzecca palpebre, labbra e nervature nettamente meglio di un altro.
- *(Solo se vuoi misurare il tetto massimo assoluto)*: con tuo consenso esplicito a spesa e upload, puoi fare un singolo giro comparativo su Meshy v6 multi-view (`--engine fal-meshy --allow-paid-cloud`) sugli stessi file clay.

---

## Fase 4 — Decisione Farfalle, Rifinitura Mesh, DfAM e Handoff `.3mf`

Confronta fianco a fianco le 7 PNG (`preview/`) del miglior run `*_bf_*` vs il miglior run `*_clean_*`:

| Esito visivo delle 5 farfalle in `*_bf_*` | Azione | Risultato |
| --- | --- | --- |
| **Ali nitide, ben staccate, spessore ≥ 0,8 mm** | **Tieni il pezzo unico `*_bf_*`** | Zero assemblaggio: stampa monocolore nero in un colpo solo + doratura a mano. |
| **Ali sfocate/raddoppiate o troppo sottili** | **Usa il miglior busto `*_clean_*` + 5 farfalle STL nitide** | Qualità massima su viso, capelli e nervature: stampale a parte a `0,08 mm`, dorale sul tavolo senza sporcare i capelli e incollale (oppure fondile in pezzo unico con `u1 mesh boolean busto.stl farfalle.stl --op union -o part_unito.stl`). |

**Pulizia finale dal `raw.glb` vincente (mai rigenerare se cambia solo base o particelle!):**
```powershell
# Se --keep-parts ha lasciato micro-granelli staccati o vuoi base più netta:
python scripts/u1 mesh repair models/donna_nera_oro/<run_vincente>/ai3d/raw.glb `
  --largest --height-mm 150 --cut-mm 0.8 -o models/donna_nera_oro/final/part.stl

python scripts/u1 preview models/donna_nera_oro/final/part.stl -d models/donna_nera_oro/final/preview
python scripts/u1 dfam models/donna_nera_oro/final/part.stl
```
Verifica che `dfam.json` sia verde (`watertight: true`, `min_wall_mm ≥ 0.8`, `bed_contact_area_mm2` ampia, `fits_safe_bed: true`). Evita `u1 mesh voxel` salvo mesh irrecuperabile (ammorbidisce i micro-rilievi).

**Handoff `.3mf` per Snapmaker Orca (`T0` = Toolhead 1):**
```powershell
python scripts/u1 handoff models/donna_nera_oro/final/part.stl `
  -d models/donna_nera_oro/final --tool T0 --material PLA
python scripts/u1 open models/donna_nera_oro/final/part.3mf
```

---

## Fase 5 — Profilo Snapmaker Orca "Qualità Galleria" su Snapmaker U1 (ugello 0,4 mm)

Parametri calibrati sulle linee guida ufficiali Snapmaker U1 / OrcaSlicer per superare la resa delle foto originali:

| Parametro | Valore consigliato | Motivo |
| --- | --- | --- |
| **Filamento** | **PLA Matte Nero** su **`T0` (Toolhead 1)** | Nasconde i layer enormemente meglio del PLA lucido della foto originale. |
| **Altezza layer** | **`0,12 mm` fisso** (o `0,10 mm`) **oppure Adaptive `0,08–0,16 mm`** (*Quality* + *Smooth*) | Pelle di viso, collo e décolleté liscia, quasi da resina. |
| **Primo layer** | **`0,20 mm`** fisso | Adesione sicura della base circolare. |
| **Pareti (Wall loops)** | **`3`** (~1,2 mm) | Zero ombre dell'infill sulla pelle; robustezza su punte capelli/ali. |
| **Riempimento** | **Gyroid `8–10%`** (testa anche `5–8%` via `u1 compare-slices`) | Sostiene lo chignon superiore senza sprecare filamento. |
| **Cucitura (Seam)** | **`Back`** (dietro tra i capelli) | Zero righe verticali su viso, collo e petto. |
| **Velocità pareti esterne** | **`40–50 mm/s`** (*Small perimeters* ~30 mm/s) | Zero ringing su labbra, palpebre, rose e punte dei capelli. |
| **Supporti** | **`Tree Organic` / `Tree Slim`**, **solo dal piatto (`On build plate only`)**, soglia `25–30°` | Stacco pulito su mento, punte posteriori, rose e ali. |
| **Top Z Distance supporti** | **`1,2–1,4 × layer_height` → `0,15–0,18 mm`** (a layer `0,12 mm`) | Non salda i rami ai capelli né lascia cedere gli sbalzi. |
| **Interface & rami** | **Top Interface Layers: `2–3`** · **Branch Distance: `3–4 mm`** | Meno rami aggrovigliati nelle ciocche sul retro. |
| **Brim** | **Outer Brim `6–8 mm`** (gap `0,10–0,15 mm`) | Stabilità totale sui 150 mm di altezza. |

**Confronto varianti prima di stampare (solo tra varianti visivamente approvate in anteprima layer):**
```powershell
python scripts/u1 compare-slices `
  models/donna_nera_oro/slice_012/part.gcode.3mf `
  models/donna_nera_oro/slice_adaptive/part.gcode.3mf
```

---

## Fase 6 — Finitura Oro a Mano & Controllo Finale

1. **Pulizia a pezzo freddo (5 min):** stacco delicato tree supports con pinzette fini + sfiammata/pistola termica rapidissima (0,5 s a distanza) contro micro-ragnatele tra i capelli.
2. **Doratura ad alto contrasto:**
   - **Opzione 1 (top tridimensionalità) — Cera dorata (*Gilding Wax* / *Rub 'n Buff Gold Leaf*):** dry-brush leggero sulle farfalle → esalta le nervature lasciando scuri i micro-solchi, quasi zero rischio di sporcare i capelli.
   - **Opzione 2 (oro pieno brillante come la foto) — Acrilico metallizzato / pennarello fine** (es. Vallejo Liquid/Metal Gold, Citadel Retributor Armour, Molotow/Posca Gold): 2 mani leggere a pennello sottile.
3. **Nero opaco al naturale:** non dare vernice lucida sul busto o perdi l'effetto vellutato del PLA Matte.

---

## Appendice A — Prompt di archivio / eventuale re-roll di `input_butterflies/{right,back,left}.jpg`

Tutte e 3 le viste sono già state generate e salvate in `input_butterflies/`. Conserviamo qui i prompt usati (partendo da `input_clean/`) nel caso servisse rigenerare una sola vista dopo il test `--multiview` (es. per allineare ancora di più la farfalla sulla tempia destra tra `right.jpg` e `back.jpg`):

- **1) `input_butterflies/right.jpg` (`90°`)** — allega `input_clean/right.jpg` + `input_butterflies/front.jpg` + foto originale `02_scultura_donna_nera_oro_retro.jpg`:
```text
Edit the first image (the matte neutral gray clay right-side 90-degree view) to add ONLY the matching sculpted matte gray clay butterflies visible from this right-side angle, keeping their exact positions, sizes, and crisp thick carved wings consistent with the second clay front image and the third original photo (especially the butterfly resting on the right-side hair/temple and the butterfly on the shoulder visible in the foreground). Keep the bust, face, hair, roses, base, framing, lighting, matte gray clay material (NO gold color), and pure white background (#FFFFFF) 100% identical to the first image.
```

- **2) `input_butterflies/back.jpg` (`180°`)** — allega `input_clean/back.jpg` + `input_butterflies/front.jpg` + foto originale `01_scultura_donna_nera_oro_lato.jpg`:
```text
Edit the first image (the matte neutral gray clay 180-degree back view) to add ONLY the edges/backs of the sculpted matte gray clay butterflies that peek out from behind the hair and upper-left temple exactly as visible in the third original back photo, consistent with the second clay front image. Keep the back hair cascade, updo bun, roses, base, framing, lighting, matte gray clay material (NO gold color), and pure white background (#FFFFFF) 100% identical to the first image.
```

- **3) `input_butterflies/left.jpg` (`270°`)** — allega `input_clean/left.jpg` + `input_butterflies/front.jpg` + foto originale `03_scultura_donna_nera_oro_profilo.jpg`:
```text
Edit the first image (the matte neutral gray clay left-side 270-degree view) to add ONLY the sculpted matte gray clay butterflies visible from this left-side angle (upper hair above the elf ear, mid-left hair cascade, and lower-left chest), keeping their exact positions, sizes, and crisp thick carved wings consistent with the second clay front image and the third original profile photo. Keep the bust, ear, hair bun, roses, base, framing, lighting, matte gray clay material (NO gold color), and pure white background (#FFFFFF) 100% identical to the first image.
```
