# Esito collaudo P1 + P2 su RTX 3090 (23 dicembre 2026)

**Branch `feature/artwork-pipeline` · Windows 11, RTX 3090 24 GB, CUDA 13.5, MSVC 2022, Snapmaker U1 (`0,4 mm`, Livello 0)**

Questo documento registra in modo riproducibile l'esito completo di **P1** (camera layer, Multi-View Consistency Check a 4 livelli, runtime nativo `Pixal3D MV` + `MapAnything Apache`) e della prima integrazione **P1 → P2** (`Pixal3D MV 1536` + rifinitura locale `Direct3D-V3 1536 --coarse-mesh` + fusione direzionale del retro con chiusura watertight), includendo tutte le tavole visive e i limiti residui aperti.

---

## 1. Ambiente GPU isolato (`D:\u1_ai3d_cache`) e pesi

- **Runtime isolato:** `D:\u1_ai3d_cache\venv-ai3d-mv` (`Python 3.12.13`, `PyTorch 2.10.0+cu130`, `triton-windows 3.6.0.post26`, `SDPA`).
- **Estensioni CUDA compilate da sorgenti ufficiali per SM 86** (zero wheel community): `FlexGEMM`, `CuMesh`, `o-voxel`, `SHI-Labs/NATTEN v0.21.6`.
- **Pesi locali (licenze verificate):**
  - `TencentARC/Pixal3D` MV shape-only (`17,55 GB`, MIT) + `DINOv3 ViT-L/16` (`1,21 GB`, Meta DINOv3 License);
  - `facebook/map-anything-apache` (`4,91 GB`, Apache 2.0);
  - `trellis-cli.exe` esistente invariato con pesi `Direct3D-V3` (`512`/`1024`/`1536` + `DINOv3 ViT-H+`, MIT).
- **Ottimizzazione VRAM in `pixal3d_mv_worker.py`:** la proiezione sparsa diretta sui soli `sparse_coords` attivi (invece di allocare `[1, 96³, 2048]` denso) ha ridotto il picco VRAM a `1536` da `23,18 GiB` a **`5,4–9,1 GiB`** (`-61%` / `-75%`).

---

## 2. Gate sintetico P1 valutato con P0 (`eval3d`, `seed = 42`)

4 viste `used` (`0°`, `90°`, `180°`, `270°`) + 2 viste `holdout` mai viste dal generatore, senza alcun riallineamento (`align=none`) e con singola trasformazione globale (`Sim(3)`):

| Caso sintetico | Ris. | VRAM alloc. | Tempo | `align=none` IoU `used` / `holdout` | `Sim(3)` 3D med / p95 | Watertight |
| --- | ---: | ---: | ---: | ---: | ---: | :---: |
| `asymmetric_gear` | `1024` | `4,62 GiB` | `135,9 s` | `0,9750` / `0,9738` | `0,062` / `0,364 mm` | sì |
| `asymmetric_gear` | `1536` | `9,08 GiB` | `201,0 s` | **`0,9821`** / **`0,9818`** | **`0,044`** / **`0,335 mm`** | sì |
| `synthetic_sculpture` | `1024` | `4,57 GiB` | `174,8 s` | `0,9740` / `0,9734` | `0,320` / `1,42 mm` | sì |
| `synthetic_sculpture` | `1536` | `5,86 GiB` | `150,9 s` | **`0,9742`** / **`0,9700`** | **`0,267`** / `1,94 mm` | sì |

![Gate sintetico P1 a 1536: overlay align=none su asymmetric_gear e synthetic_sculpture (front e holdout)](risultati_p1_p2/01_p1_gate_sintetico.jpg)

---

## 3. Prova su turnaround reale con incoerenze intenzionali (P1)

Ingresso: foglio turnaround a 4 viste (`2000 × 1125`, ritagliato tramite componenti connesse 2D per preservare le punte sporgenti della luna, `hfov = 8°`, `seed = 42`) con **due incoerenze inserite di proposito**:
1. **Mirroring interno sulle gambe in `right` (`90°`):** le gambe ripetono `flip_x(left)` mantenendo la gamba sollevata davanti alla gamba piantata (contraddizione d'occlusione confermata anche dalle mappe `depth_z` di `MapAnything`), mentre volto e busto su `right` sono genuini (`corr = 0,399–0,434`).
2. **Shift orizzontale + mano sinistra staccata in `back` (`180°`):** luna e basetta sono allineate (`dx ≈ -2 px`), ma il corpo in `back` è spostato (`dx = +17,4 px`) con la mano sinistra staccata dalla corda.

### Risultato del Multi-View Consistency Check e delle 3 prove `Pixal3D MV`

- `u1 mv-check` ha rilevato automaticamente sia `INTERNAL_MIRROR_CONFLICT` su `right` (`edge_corr = 0,752`, `luma_corr = 0,728`, `support right = 0,697` vs `left = 0,872`) sia il disallineamento `front ↔ back` (`IoU = 0,818`).
- Dalle osservazioni sul campo abbiamo integrato in `src/u1tools/mv_consistency.py`: (a) localizzazione **per bande verticali** del mirroring (per mascherare solo la regione specchiata senza perdere volto/luna/busto) e (b) ancoraggio della vista canonica `front` con `SILHOUETTE_SHIFT_CONFLICT` localizzato su `back`.

| Prova `Pixal3D MV` | Configurazione | VRAM alloc. | Tempo | `front` IoU / p95 | Mani su corde (`rear`) | Occlusione gambe (`right`) | Fondo (`bottom`) |
| --- | --- | ---: | ---: | ---: | --- | --- | --- |
| **Run 1 (`1024`)** | 4 viste grezze (difetti non mitigati) | `4,45 GiB` | `119,0 s` | `0,865` / `18,0 px` | Mano sx staccata | Conflitto cosce | Piatto |
| **Run 2 (`1024`)** | 3 viste (scarto intero `right` + maschera `back`) | `4,41 GiB` | `118,0 s` | `0,913` / `12,0 px` | Entrambe sulle corde | Corretta (sx davanti) | Scanalature + fori |
| **Run 3 (`1536`)** | 4 viste + maschere regionali (`right` gambe + `back` corpo) | **`5,42 GiB`** | `140,7 s` | **`0,913` / `9,5 px`** | **Simmetriche sulle corde** | **Corretta (sx davanti)** | **100% piatto** |

![Confronto P1 su turnaround reale: Run 1 (1024 grezzo), Run 2 (1024 3 viste), Run 3 (1536 4 viste + maschere regionali)](risultati_p1_p2/02_p1_coerenza_run1_2_3.jpg)

---

## 4. Limite emerso sul volto con sola P1 e svolta composita P1 → P2 (`Direct3D-V3 1536` + fusione retro)

### Perché sola P1 (`Pixal3D MV 1536`) NON regge il confronto `1:1` sul volto con Rodin
Ispezionando `1:1` il volto (pannello 3 della tavola sotto), **Run 3 (`1536`) non somiglia al soggetto**: inventa una riga centrale a "V", perde l'orecchio/orecchino e sfoca lo sguardo. Due cause tecniche verificate nel codice:
1. A figura intera (`1074 px`), il viso vero e proprio è alto solo `~90 px` (`8%` dell'altezza) → in `DINOv3 ViT-L/16 + NAF 512` occupa appena `~5 × 5` patch (`~43 px`).
2. `DinoV3ProjMultiViewFeatureExtractor` fonde le viste con `multiview_fusion = "average"` senza controllo di visibilità: i capelli laterali di `left`/`right` vengono mediati sopra fronte e occhi di `front`.

### Soluzione implementata: pipeline composita `P1 → P2` (`u1 mv-reconstruct --refine direct3d`)
1. **Stadio P1 (`Pixal3D MV 1536`):** costruisce la base multi-vista coerente (`mv_base.glb` in frame canonico Y-up) con posa, mani, gambe e retro corretti.
2. **Stadio P2 (`Direct3D-V3 1536 --coarse-mesh`):** riscolpisce i dettagli ad alta frequenza (`DINOv3 ViT-H+`, `15` step, `cfg 4,0`, `--d3d-max-tokens 56000`, `55.711` patch, `6,72M` triangoli, `17m29s`) guidato da `front.png`, recuperando `1:1` riga asimmetrica laterale, occhi anime con palpebre/iridi, sopracciglia, espressione, orecchio con orecchino, clavicole e cosce lisce.
3. **Stadio `fuse-p2` (fusione direzionale + pulizia manifold GPU in `9,6 s`):**
   - elimina le micro-sacche interne a volume negativo generate dal Marching Cubes sparso di Direct3D (`5` shell negative rimosse: senza questo filtro venivano trascinate attraverso le guance);
   - protegge matematicamente il `100%` delle superfici visibili dal fronte tramite z-buffer ortografico (`w_rear = 0,0` su tutto il volto e il corpo anteriore);
   - fonde dolcemente le sole superfici posteriori occluse (`-n_z > 0,35`) sulla base multi-vista P1 (`cuBVH.unsigned_distance`), ripristinando ciocche posteriori dei capelli e tasche dei pantaloncini (eliminando la granulosità del retro causata dal condizionamento single-view di Direct3D);
   - applica decimazione GPU QEM (`CuMesh.simplify`) direttamente da `6,72M` → `~0,81–1,0M` triangoli senza ri-voxelizzare a `1024`, seguita da pulizia `manifold3d` + pinch-edge float32 (`watertight: true`, `winding_consistent: true`).

### Confronto `1:1` sul volto: Originale vs Rodin vs sola P1 vs P1+P2 Fused (`1536`)

![Confronto 1:1 sul volto: Originale, Rodin Gen-2, sola P1 Pixal3D MV 1536, P1+P2 Fused 1536 Front e 3/4](risultati_p1_p2/03_p1_p2_volto_vs_rodin.jpg)

### Verifica completa a 7 angolazioni + `3/4` Rodin della mesh finale `P1+P2 Fused v3`

![Verifica completa 7 viste + 3/4 di P1+P2 Fused v3 watertight (810.984 triangoli, appoggio 4.755 mm²)](risultati_p1_p2/04_p1_p2_finale_7viste.jpg)

---

## 5. Metriche finali `P1+P2 Fused v3` e limiti residui aperti

- **Mesh finale a `150 mm` (con taglio piano di `0,25 mm` alla base):** `810.984` triangoli, `watertight: true`, `winding_consistent: true`, ingombro `59,9 × 99,7 × 149,8 mm`, appoggio sul piatto **`4.755,07 mm²`**.
- **Limiti residui ancora aperti (dichiarati apertamente per i prossimi cicli P2):**
  1. **`min_wall_mm = 0,153 mm`** a `150 mm` di altezza (su dettagli sottili raw come orecchino/frange dei pantaloncini: prima della stampa su ugello `0,4 mm` serve ispessimento locale o scala maggiore + controllo strati in Snapmaker Orca).
  2. **Sporgenza sopra le mani:** un piccolo artefatto del coarse P1 vicino alle dita è stato ispessito da Direct3D-V3 in una sporgenza verticale sopra la corda (`Right`, `Left`, `3/4`).
  3. **Rocce e margine basetta:** le rocce ereditano ancora le piramidi regolari dal coarse P1, il margine orizzontale attorno alle rocce conserva leggera grana fine (visto di taglio da `front.png`), e la calotta superiore dei capelli sul `3/4` resta leggermente squadrata.
  4. **Stampa fisica:** slicing e stampa fisica del caso studio non ancora eseguiti.
