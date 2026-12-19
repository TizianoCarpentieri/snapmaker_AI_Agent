# Piano Operativo — Scultura Donna Nera e Oro (15 cm) su RTX 3090 + Snapmaker U1

Piano passo-passo verificato sulle documentazioni ufficiali (**Microsoft TRELLIS.2-4B**, **`pwilkin/trellis.cpp`**, **Snapmaker U1**, **Snapmaker Orca**) e allineato alla repo `snapmaker_AI_Agent` (`feature/artwork-pipeline`).

> **Come avviare l'agente stasera sulla RTX 3090:**
> Dopo `git pull`, chiedi al tuo agente:
> *"Leggi `AGENTS.md`, `PROJECT_INDEX.md` e `models/donna_nera_oro/PIANO_DONNA_NERA_ORO.md`. Verifica il PC (`u1 doctor` e `u1 route photo --views 3 --need-slice`), dimmi cosa manca prima di installare qualsiasi cosa e guidami fino al `.3mf` definitivo ad altissima qualità."*

> **Nota Git temporanea:** tutti gli 8 input clay (entrambi i set 360°) e questo piano sono tracciati temporaneamente sul branch `feature/artwork-pipeline` per trovarli subito con `git pull` sulla RTX 3090. Le cartelle `run_*`, i `.glb`, `.stl`, `.3mf` e `.gcode` generati restano esclusi da `.gitignore`. Prima di un eventuale merge su `main`, rimuovere `models/donna_nera_oro/` dal tracking se si vuole mantenere la repo pubblica priva di casi personali.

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
| **`run_PIXAL3D_bf_1536_fov30_SOLID`** *(VINCITORE LOCALE)* | **Pixal3D `1536`, `--fov 30`, `--band 1` + solidificazione lossless** | **`10,5 min` GPU + `65 s` CPU** | **`6,23M` · `248,6 cm³` · `bed 1.801 mm²` · `wt=True` · `edge p50/p95/p99 = 0,145/0,682/1,233 mm`** | **`~8,5 / 10` (confermato dall'utente):** *"volto, labbra, naso, mento, seno scoperto e cascata di capelli sono praticamente allo stesso livello di `rodin_mv`"*. Base piatta a **`0,0°`**; 4/5 farfalle nette (la farfalla alta a sx si fonde leggermente nei boccioli). |
| **`run_PIXAL3D_bf_1536_fov30_QEM12M`** *(PRINT-READY CLI)* | **`u1 mesh solidify --target-faces 1200000 --height-mm 150` (solidificazione + GPU QEM `post-replay` + re-seat base)** | **`104 s` totali (QEM GPU `3,0 s`)** | **`1,15M` (`part.3mf` `13,82 MB`) · `248,6 cm³` · `bed 1.825,9 mm²` · `wt=True`** | **Visivamente indistinguibile dal `6,23M`** su viso, porcellana pelle, seno, capelli e retro; base circolare perfettamente piana e peso `.3mf` identico a Rodin (`13,8 MB` vs `13,0 MB`). |
| `run_D3DV3_bf_1024_s42` | Direct3D-V3 puro `1024³`, `cfg=7.0`, `10 step`, `max_tokens=56000` | `11,9 min` | `9,75M` (sparse MC) | **5/5 farfalle affilatissime** e base piana solida, ma micro-rugosità/grinze visibili su guance e petto. |
| `run_COMBO_MV4_D3DV3_1024` | **MV4 (4 viste) → Direct3D-V3 `1024³` (`--coarse-mesh`, `cfg=5.0`, `14 step`, `56000` tok)** | `13,0 min` | `7,30M` | **Miglior combo 360° (`~8 / 10`):** 5/5 farfalle con nervature nitide, profilo 3/4 `right.jpg` e taglio braccio esatti, base piatta `0,0°`, micro-increspatura residua sulle guance (~80% ridotta vs `cfg=7.0`). |
| `run_COMBO_PIXAL3D_D3DV3_1024` | Pixal3D coarse → Direct3D-V3 `1024³` (`cfg=5.0`, `14 step`) | `13,5 min` | `8,18M` | Fronte nitido ma artefatti/grumi sui capelli posteriori. |
| `run_INVRENDER_MV4_v1→v4` | Differentiable Inverse Rendering nativo CUDA SM 86 (flat-face + SSAO + LargeSteps PCG) su MV4 QEM `739K` | `~107 s` | `739K` | Porta `MV4` da `5/10` a `~6,5/10` con superficie pulita; applicato invece sopra `MV4→D3DV3` (`run_ULTIMATE_MV4_D3DV3_INVRENDER`) peggiora il dettaglio nitido per micro-frammenti staccati che distorcono la silhouette chamfer. |

Tavola comparativa visiva salvata in [CONFRONTO_LOCALE_VS_RODIN.png](CONFRONTO_LOCALE_VS_RODIN.png).

### 3. Perfezionamenti promossi nella CLI `u1` (`src/u1tools/`)
Tutte le scoperte validate in Sessione 2 sono ora integrate e coperte da test automatici (`pytest` 90/90 verdi):
1. **Supporto nativo `--engine pixal3d` e `--engine direct3d`** in `u1 photo`, `u1 route` e `u1 doctor` (`tiers.ai3d_local_pixal3d`, `tiers.ai3d_local_direct3d`), con `--fov`, `--dump-bg` (salva `ai3d/cutout.png` per ispezione maschera BiRefNet), `--coarse-mesh`, `--d3d-steps`, `--d3d-cfg` e tetto sicuro `--d3d-max-tokens 56000` (`< 65.535` CUDA `gridDim`).
2. **Fix nativo frame Y-up per Pixal3D** in `trellis.post_to_glb(..., y_up=True)`.
3. **Solidificazione interna lossless (`u1 mesh solidify` / `u1 photo --solidify`):** riempie le fette 2D lungo Z, erode il nucleo interno (chiusura per-fetta alla base per non bucare la gola del piedistallo) e lo unisce via `manifold3d` senza toccare 1 singolo vertice della pelle esterna.
4. **Decimazione GPU/C++ QEM pulita (`--target-faces 1200000`):** usa `post-replay.exe --no-remesh` in modalità OBJ pura `v`/`f` (aggira il bug MSVC sui `.post`, ~3 s su RTX 3090) seguita da micro-spianatura della base a `Z=0` per mantenere area di appoggio e watertightness con peso file paragonabile a Rodin.

### 4. Prossimo traguardo — Sessione 3: test sulle foto originali nero e oro vs `rodin_orig_mcp` (`10 / 10`)
Con la pipeline perfezionata integrata in `u1`:
1. **Audit cutout (`--dump-bg`)** sulle foto originali nero-oro (verifica che BiRefNet non mangi ciocche nere lucide e confronto A/B con eventuale recupero leggero ombre).
2. **Calibrazione `--fov` a `1024` (~5 min) → spinta `Pixal3D 1536` + `--solidify` + `--target-faces 1200000`** (eventuale confronto `MV → Direct3D-V3` se fornite più foto originali).
3. **Confronto diretto 7 viste + tavola affiancata** contro `rodin_orig_mcp` (`10 / 10`) e handoff `.3mf` per Snapmaker Orca (`T0` = Toolhead 1).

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
