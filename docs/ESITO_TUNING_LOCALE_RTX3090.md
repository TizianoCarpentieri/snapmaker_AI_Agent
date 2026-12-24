# Esito Tuning Locale Avanzato RTX 3090 + Pre-processing VLM (24 dicembre 2026)

**Branch `feature/artwork-pipeline` · Windows 11, NVIDIA GeForce RTX 3090 24 GB, Antigravity (Gemini VLM), Snapmaker Orca 2.4.2 (`0,4 mm`)**

Questo report documenta la serie completa di esperimenti locali (zero crediti cloud, zero nuovi pesi scaricati) progettati per verificare fin dove si riesce a spingere la pipeline locale `P1 (Pixal3D MV 1536) → P2 (Direct3D-V3 1536 + fuse-p2)` su **entrambi i casi di riferimento** (`donna_nera_oro` da 4 foto reali smartphone e `test_swing` da turnaround stilizzato) sfruttando parametri calibrati e pre-processing guidato dal VLM nativo dell'harness:
- **Normalizzazione framing VLM + stima ottica calibrata** sulle 4 foto a mano libera di `donna_nera_oro`;
- **Filtro notch FFT mascherato sulla sola pelle** per rimuovere le righe di stampa FDM senza toccare palpebre, labbra, capelli e farfalle;
- **Maschere di confidenza VLM v4 su mani/gambe/retro** su `test_swing` (neutralizzando lo sfalsamento artistico di `25 px` sulle mani tra viste laterali e fronte);
- **Ablazione pura `Direct3D-V3 1536` senza coarse (`S3`)** e **test ROI 1:1 ad alta densità (`S4a`/`S4b`)** su volto e mani.

Per il confronto precedente sul paradigma VLM-to-3D e le 3 strade (`Strada 1 / 2 / 3`), vedere [ESITO_BENCHMARK_VLM_3D.md](ESITO_BENCHMARK_VLM_3D.md).

---

## 1. Caso A — `donna_nera_oro` (4 foto reali smartphone a mano libera)

### 1.1 Pre-processing VLM (Framing + FFT De-striping)
1. **Cutout BiRefNet a framing 1:1 esatto** su tutte e 4 le foto originali (`v1` `0°`, `02_retro` `~74°`, `01_lato` `180°`, `03_profilo` `~265°`), verificati visivamente con tutte e 5 le farfalle e i riccioli scuri intatti.
2. **Normalizzazione framing 1600×1600** (altezza soggetto uniforme `1360 px`, piedistallo centrato su `x=800, y_bot=1480`): ha aumentato la coerenza visual-hull leave-one-out sul fronte da **`0,619` → `0,744`** (media 4 viste `0,7254` a `az=0,74,180,265`, `el=15°`, `fov_sq=46,2°` derivato da `MapAnything` `35,5°` con padding senza stiramento `4/3`).
3. **Filtro notch FFT orizzontale mascherato sulla sola pelle** (`front_destriped_rgba.png`): attenua selettivamente la periodicità delle righe FDM su guance, collo e décolleté proteggendo palpebre, labbra, capelli e farfalle.

![Audit pre-processing VLM: filtro FFT anti-righe FDM mascherato sulla sola pelle](risultati_rnd/07_donna_audit_fft_destripe.jpg)

### 1.2 Scorecard Tecnica `donna_nera_oro` (150 mm Z-up, watertight + slicing Snapmaker Orca 2.4.2)

| Variante | Configurazione | Tempo GPU | Triangoli | Watertight | Appoggio (`bed_contact`) | Volume | `min_wall` | Slicing Orca 2.4.2 + `check-gcode` |
| --- | --- | ---: | ---: | :---: | ---: | ---: | ---: | --- |
| **Rodin Orig MCP** *(target cloud)* | 4 foto orig. → Rodin | Cloud | `998.266` | ✅ | `2.073,7 mm²` | `346,7 cm³` | `0,590 mm` | Verificato (riferimento `part.3mf`) |
| **D1 · P1 MV 1536** | `Pixal3D MV 1536`, `ss=20/6,5`, `shape=20/6,0` | `~3 min` | `1.293.406` | ✅ | `1.757,5 mm²` | `182,4 cm³` | `0,217 mm` | Base multi-vista per `D2`/`D3` |
| **D2 · P1→P2 Raw** | `D1` + `Direct3D-V3 1536`, `cfg=3,5`, `18` step + `fuse-p2` | `33 min` (`1989 s`) | `956.014` | ✅ | `1.818,8 mm²` *(tilt `2,13°`)* | `304,9 cm³` | `0,087 mm` *(punta ali)* | Non eseguito (superata da `D3`) |
| **D3 · P1→P2 FFT** *(migliore locale)* | `D1` + `Direct3D-V3 1536`, fronte FFT, `cfg=2,8`, `22` step + `fuse-p2` | `37 min` (`2218 s`) | `937.572` | ✅ | **`1.826,4 mm²`** *(tilt `2,21°`)* | `305,2 cm³` | `0,093 mm` *(punta ali)* | ✅ **`4 h 25 min` · `105,3 g` PLA** · `750` layer `0,20 mm` · `Z: 0,20→150,05 mm` · `0` errori |

> **Nota tecnica su STL float32:** `fuse-p2` produce `fused_p2.glb` già watertight (`manifold_cleaned: true`), ma esportare l'STL intermedio in scala unitaria `~1,0` può ri-collassare micro-spigoli pinch in float32. Risolvere la mesh con `manifold3d` alla scala reale (`150 mm`), livellare il piedistallo via SVD (`2,1–2,2°`), tagliare la base a `Z = 0,65 mm` ed esportare via `u1tools.mesh._export` ripristina la chiusura `watertight: true` e `> 1.800 mm²` di appoggio piano.

### 1.3 Tavole Comparative `donna_nera_oro`

![Confronto 1:1 volto (5 pannelli): Foto reale, Rodin Orig MCP, D1, D2, D3](risultati_rnd/08b_donna_volto_5way_1to1.jpg)

![Matrice completa 4x7 viste donna_nera_oro: Rodin Orig MCP vs D1 vs D2 vs D3](risultati_rnd/08_donna_tuning_4way.jpg)

### 1.4 Verdetto Onesto — `donna_nera_oro`
- **Cosa è migliorato sul solo fronte (`D3` vs vecchi test locali):** abbassare `--d3d-cfg` da `5,0` a **`2,8`**, salire a **`1536³` / `22` step** sopra una base `Pixal3D MV 1536` calibrata e applicare il **de-striping FFT mascherato** ha eliminato le righe FDM e la "pelle fritta" sul viso frontale, rendendo la sola vista **frontale** accettabile (pelle liscia, palpebre chiuse, 5 farfalle).
- **Limiti gravi verificati (confermati dal feedback utente):**
  1. **Lati destro e sinistro (`right74` / `left265`) completamente sbagliati rispetto all'originale:** fuori dalla vista frontale, i volumi laterali, il profilo, la distribuzione di capelli/spalle e le proporzioni di profondità divergono pesantemente sia dalle foto originali sia da `Rodin Orig MCP`.
  2. **Retro e chignon (`rear` / `top`):** dove `fuse-p2` fonde il retro occluso sulla base `D1`, restano micro-ruvidità e grana sui capelli posteriori e sullo chignon rispetto alle ciocche pulite di Rodin.
  3. **Spessore punte farfalle (`min_wall = 0,093 mm` vs `0,590 mm` di Rodin):** le estremità delle ali di `D3` scendono sotto i `0,8 mm` DfAM.
  4. **Circolarità del basamento (`bottom`):** la base di `D3` è piana (`1.826 mm²`), ma leggermente ovale rispetto al cerchio tornito di Rodin.

---

## 2. Caso B — `test_swing` (bambina su altalena a falce di luna, turnaround 4 viste)

### 2.1 Scorecard Tecnica `test_swing` (150 mm Z-up, 1 trasformazione globale, camere ortografiche)

| Variante | Configurazione | Tempo GPU | `front` IoU | `left` IoU | Media IoU (`F+L`) | p95 (`F+L`) | Appoggio (`bed_contact`) | Sbalzi `>45°` | Note & Slicing Orca 2.4.2 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **Rodin Raw** *(riferimento)* | 1 vista `front` → Rodin | Cloud | `0,8657` | **`0,8960`** | **`0,8809`** | `11,17 px` | `0,0 mm²` ❌ | `5.864 mm²` | ✅ `3h53m` · `55,8 g` (`0,16 mm`) |
| **Old P1+P2** *(baseline locale)* | `P1` v3 + `D3D cfg=4,0`, `15` step | `~15 min` | `0,8852` | `0,8251` | `0,8552` | `16,68 px` | `4.771 mm²` ✅ | `2.013 mm²` | ✅ `4h12m` · `58,7 g` · mani/calotta difettose |
| **S1 · P1 Mask v4** | `Pixal3D MV 1536`, maschere mani/gambe/retro, `24` step, `cfg=5,5` | `2,9 min` (`175 s`, `5,5 GiB` VRAM) | **`0,9033`** | `0,8534` | `0,8784` | `13,72 px` | `4.563 mm²` ✅ | `7.741 mm²` | Mani e calotta **pulite**; bocca morbida (`~5×5` patch) |
| **S2 · P1(S1)→P2** *(migliore locale)* | `S1` + `Direct3D-V3 1536`, `cfg=3,0`, `18` step + `fuse-p2` | `19,6 min` (`1176 s`) | `0,8864` | `0,8398` | `0,8631` | `16,72 px` | **`4.563 mm²`** ✅ | **`1.977 mm²`** | ✅ **`2 h 17 min` · `42,7 g` PLA** (`0,20 mm`, `Z: 0,20→150,05 mm`, `0` errori) |
| **S3 · D3D Pure** *(ablazione)* | `Direct3D-V3 1536` **senza coarse**, `cfg=3,2`, `18` step | `18,5 min` (`1110 s`) | `0,8311` | `0,3192` ❌ | `0,5751` ❌ | `117,5 px` ❌ | `2.687 mm²` | `1.680 mm²` | Luna diventa anello/ciambella; corde verticali |
| **S4a · ROI D3D Pure** | `front_head_crop.png` → `Direct3D-V3 1536` senza coarse | `19,9 min` (`1194 s`) | — | — | — | — | — | — | ❌ **Collasso in piastrella 2D piatta** (`TRELLIS.2` Stage-1) |
| **S4b · ROI Pixal3D** | `front_head_crop.png` → `Pixal3D 1536`, `fov=12°`, `24` step | `15,3 min` (`916 s`) | — | — | — | — | — | — | ✅ **Volto e mani 3D molto più pieni/espressivi** (ma corde sdoppiate e sfaccettatura fallback senza QEM) |

### 2.2 Tavole Comparative `test_swing` e Test ROI 1:1

![Matrice 5x5 test_swing: Rodin Raw, Old P1+P2, S1, S2, S3](risultati_rnd/09_swing_tuning_5way.jpg)

![Confronto ROI 1:1 testa+mani: Input ROI, Rodin Raw, S2, S4a (collasso), S4b (Pixal3D 1536 ROI)](risultati_rnd/10_swing_roi_head_hands.jpg)

### 2.3 Verdetto Onesto — `test_swing` (miglioramento reale ma modesto: ~`+0,5` voti, ancora lontano da un risultato decente)
1. **Confronto diretto `S2` vs `S3` (punti di forza divisi e nessun vincitore completo):**
   - **`S2` (`P1(S1)→P2`, `cfg=3,0`, `18` step)** migliora rispetto al vecchio `P1+P2` su mani, calotta superiore (non più allargata), **inclinazione delle corde in avanti** (senso reale di dondolio) e **profilo laterale del volto**.
   - **`S3` (`Direct3D-V3` puro senza coarse)** riesce invece **meglio su mani e polsi**, ma senza la base multivista `P1` **perde completamente l'inclinazione dell'altalena** (corde verticali, nessun movimento in avanti, `left IoU = 0,319`) e trasforma la falce di luna in una ciambella.
2. **Rocce/montagne sotto l'altalena insufficienti in entrambe (`S2` e `S3`):** restano piramidi/coni artificiali ben lontani dalla naturalezza di Rodin (sostituibili solo con geometria procedurale/Voronoi esterna, come in `Strada 3`).
3. **Volto stilizzato ancora distante da Rodin:** `Direct3D-V3` (`S2`) incide letteralmente i tratti 2D dell'iride sull'occhio restando piatto/inespressivo, mentre **Rodin Gen-2.5** scolpisce orbite e guance 3D più credibili (pur alzando naso/bocca e perdendo l'orecchino). Nel complesso il tuning locale guadagna circa **mezzo voto** rispetto al ciclo precedente, restando ancora lontano da uno standard soddisfacente per statuine complesse.
4. **Esito ROI 1:1 (`S4a` vs `S4b`) per eventuali futuri *Crop & Graft*:**
   - **Mai** passare un ritaglio troncato di testa/busto a `Direct3D-V3` senza `--coarse-mesh` (`S4a` collassa in una lastra piatta 2D).
   - **`Pixal3D 1536` sul solo crop testa+mani (`S4b`, `fov=12°`, `24` step)** produce guance, naso e labbra 3D più pieni rispetto a `S2` full-body, ma sdoppia le corde e richiede QEM + innesto chirurgico ancora da validare.

---

## 3. Sintesi Operativa: Quale Pipeline Scegliere Oggi

| Tipo di soggetto | Miglior flusso oggi verificato | Limite noto da gestire |
| --- | --- | --- |
| **Busto / scultura fotografica reale (3–4 foto)** | **Per qualità 360° completa oggi: Rodin Gen-2.5** (con consenso per job) + rifinitura/verifica `u1` (base piana, DfAM, `.3mf`). **In 100% locale (`D3`):** cutout BiRefNet + normalizzazione framing VLM + de-striping FFT pelle → `Pixal3D MV 1536` → `Direct3D-V3 1536 --coarse-mesh` (`cfg 2,8`, `22` step) + `fuse-p2` | In locale `D3` è decente **solo dal fronte**: i **lati destro e sinistro** restano completamente sbagliati rispetto all'originale, insieme a micro-ruvidità sul retro/chignon e punte ali sottili (`0,093 mm`) |
| **Personaggio full-body stilizzato / anime (1–4 viste)** | **Ibrido consigliato:** **Rodin Gen-2.5** (con consenso per job) per il nucleo organico espressivo + **VLM/CAD/Blender** per base piana `Z=0`, parti geometriche esatte, micro-pulizia non distruttiva e `.3mf` multicolore. **In 100% locale (`S2` + `VLM-Blueprint`):** `Pixal3D MV 1536` con maschere VLM (`24` step, `cfg 5,5`) → `Direct3D-V3 1536` (`cfg 3,0`, `18` step) + sostituzione basetta/rocce/corde/luna via CAD/Voronoi | In locale il tuning porta solo ~`+0,5` voti (ancora lontano da un risultato decente): `S2` tiene meglio inclinazione corde e profilo, `S3` mani/polsi ma perde il dondolio, rocce scadenti in entrambe e volto ancora piatto rispetto a Rodin |
| **Parti meccaniche, basamenti, cornici, incastri** | **100% CAD / procedurale (`build123d` / `OpenSCAD` / `manifold3d`)** | Nessun generatore neurale AI sostituisce il CAD su quote, simmetrie e tolleranze |

---

## 4. Artefatti & Riproducibilità

- Script di laboratorio (riutilizzabili in [scripts/vlm3d_lab/](../scripts/vlm3d_lab/)): `prepare_tuning_inputs.py`, `run_donna_tuning.py`, `finalize_donna_metrics.py`, `run_swing_tuning.py`, `finalize_swing_boards.py`.
- Tavole compatte versionate in [docs/risultati_rnd/](risultati_rnd/): `07_donna_audit_fft_destripe.jpg`, `08_donna_tuning_4way.jpg`, `08b_donna_volto_5way_1to1.jpg`, `09_swing_tuning_5way.jpg`, `10_swing_roi_head_hands.jpg`.
- Stato stampa fisica: **slicing reale Snapmaker Orca 2.4.2 + `u1 check-gcode` verificati su `D3` e `S2`; stampa fisica su piatto ancora aperta.**

---

## 5. Note e Commenti dell'Utente

- *Verdetto visivo diretto dell'utente (24/12/2026):*
  - **`donna_nera_oro`:** «I risultati sono decenti soltanto dalla vista frontale, mentre il lato, sia destro che sinistro, è completamente sbagliato rispetto all'originale.»
  - **`test_swing` (`S2` vs `S3`):** «La ragazza che si dondola è sicuramente meglio rispetto a prima, soprattutto con le mani, però in `S3` la corda non sembra inclinata, non sembra che si stia dondolando in avanti, cosa che invece è venuta meglio in `S2`. Il profilo è venuto meglio in `S2`, le mani e i polsi sono venuti meglio in `S3`. Le montagne sotto l'altalena non sono venute granché né tra `S2` né tra `S3`.»
  - **Giudizio complessivo sul tuning locale:** «Sicuramente c'è stato un miglioramento, ma ancora non siamo migliorati così tanto, abbiamo guadagnato un mezzo voto in più rispetto a quello che era prima, ancora lontani da qualcosa di decente.»
