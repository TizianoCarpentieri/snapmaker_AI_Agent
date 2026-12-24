# Esito Benchmark R&D — Paradigma Harness-Native VLM → 3D vs Rodin (24 dicembre 2026)

**Branch `feature/artwork-pipeline` · Windows 11, RTX 3090 24 GB, Antigravity (Gemini), Snapmaker Orca 2.4.2 (`0,4 mm`, layer `0,16 mm`)**

Questo documento archivia in modo riproducibile il primo esperimento comparativo sul paradigma **Harness-Native VLM → 3D** (usando il modello visivo nativo dell'harness attivo senza API esterne, con codice di laboratorio in [scripts/vlm3d_lab/](../scripts/vlm3d_lab/vlm_grid.py)), messo a confronto sullo stesso benchmark oggettivo a 4 pilastri contro **Rodin Raw** (`base.stl`, `1.000.000` tris) e il precedente locale **P1+P2 Fused v3**.

---

## 1. Validazione del Ponte `VLM-Harness → Coordinate 3D Metriche`

Per verificare prima la precisione reale delle coordinate spaziali ricavabili da un VLM di frontiera senza API dedicate, abbiamo costruito [scripts/vlm3d_lab/vlm_grid.py](../scripts/vlm3d_lab/vlm_grid.py) (crop zoomati con griglia calibrata in pixel originali + triangolazione multi-vista `DLT` auto-verificata tramite errore di riproiezione + ray-casting su depth buffer pinhole).

- **Test cieco su oggetto sintetico (8 landmark 3D nascosti su 150 mm):**
  - Errore 3D mediano: **`0,218 mm`** (`0,14%` dell'altezza)
  - Errore 3D punta naso / occhi / orecchino su crop 3×: **`0,096 – 0,191 mm`**
  - Errore 3D massimo (corpo intero 1×): **`0,610 mm`** · Errore 2D mediano: **`1,35 px`**
- **Diagnostica automatica sul turnaround reale (`test_swing`):** il residuo epipolare ha individuato automaticamente sia la natura **ortografica pura** del turnaround (`hfov → 0,5°`, azzerando un bias prospettico di `13 px` alla base) sia uno **sfalsamento artistico di `25 px`** sull'altezza delle mani tra la vista frontale e quella laterale.

---

## 2. Scorecard Oggettiva delle 5 Varianti (150 mm, slicing reale Snapmaker Orca 2.4.2)

Le 3 strade sperimentate:
- **Strada 1 (`VLM-Pure-Local`, 100% locale, zero Rodin):** `P1+P2` locale + arrotondamento RBF calotta posteriore + rimozione sporgenza mano + smoothing Taubin per regione + basetta CAD `build123d` + rocce Voronoi sfaccettate da visual-hull 4 viste + orecchino `1,10 mm`.
- **Strada 2 (`VLM-Surgical`, chirurgia su Rodin `1M` tris):** livellamento piano base + deformazione `RBF` locale sui landmark facciali + cancellazione armonica ($\Delta V = 0$) del rilievo sullo scollo + orecchino `1,10 mm`.
- **Strada 3 (`VLM-First Blueprint`, 100% locale + 4-testine U1):** basetta CAD, rocce Voronoi, falce di luna analitica, tavoletta inclinata `-3,7°`, corde elicoidali a 3 trefoli e orecchino generati in codice puro dal blueprint 3D VLM + personaggio organico locale + `.3mf` nativo a 4 corpi (`T0–T3`).

| Metrica (150 mm Z-up, 1 trasf. globale) | A · Rodin Raw | B · P1+P2 v3 | 1 · VLM-Local | 2 · VLM-Surgical | 3 · VLM-Blueprint |
| --- | ---: | ---: | ---: | ---: | ---: |
| **Triangoli** | `1.000.000` | `810.984` | `582.314` | `994.974` | `463.120` |
| **`front` IoU / `left` IoU** | `0,8657` / **`0,8960`** | `0,8852` / `0,8251` | **`0,9013`** / `0,8496` | `0,8697` / `0,8895` | `0,8691` / `0,8420` |
| **Media IoU / p95 (`front+left`)** | **`0,8809`** / `11,17 px` | `0,8552` / `16,68 px` | `0,8755` / `12,11 px` | `0,8796` / **`10,93 px`** | `0,8556` / `15,00 px` |
| **Errore medio rapporti 2D volto** | `0,0907` | `0,0144` | `0,0109` | `0,0136` | `0,0109` |
| **Appoggio piatto (`bed_contact`)** | **`0,0 mm²`** ❌ | `4.771,0 mm²` ✅ | `4.601,8 mm²` ✅ | `4.271,4 mm²` ✅ | `4.583,8 mm²` ✅ |
| **Sbalzi `>45°`** | `5.864,3 mm²` | `2.012,9 mm²` | `1.980,9 mm²` | **`1.607,9 mm²`** | `2.153,9 mm²` |
| **Slicing Orca 2.4.2 + `check-gcode`** | ✅ `3h53m` · `55,8 g` | ✅ `4h12m` · `58,7 g` | ✅ `4h09m` · `59,0 g` | ✅ `3h54m` · `55,7 g` | ✅ `4h02m` · `57,3 g` (+ 4T) |

---

## 3. Tavole Visive Comparative

![Matrice comparativa 5x6: Rodin Raw, P1+P2, Strada 1, Strada 2, Strada 3](risultati_rnd/01_vlm_benchmark_5way_master.jpg)

![Confronto volto 1:1 — Input vs Rodin Raw](risultati_rnd/02_vlm_volto_input_vs_rodin.jpg)

![Confronto volto 1:1 — Input vs Strada 1 (VLM-Local)](risultati_rnd/03_vlm_volto_input_vs_strada1.jpg)

![Confronto volto 1:1 — Input vs Strada 2 (VLM-Surgical)](risultati_rnd/04_vlm_volto_input_vs_strada2.jpg)

![Confronto volto 1:1 — Input vs Strada 3 (VLM-Blueprint)](risultati_rnd/05_vlm_volto_input_vs_strada3.jpg)

---

## 4. Verdetto Visivo Onesto e Lezioni Verificate (con feedback diretto dell'utente)

1. **Le metriche 2D possono ingannare l'occhio 3D (lezione chiave):**
   - **Rodin Raw rimane nettamente la strada più convincente a livello scultoreo complessivo:** profondità 3D reale su volto/orbite/zigomi, mani e dita anatomiche sulla corda, pelle liscia e rocce naturali — pur sollevando naso/bocca, perdendo l'orecchino e avendo base non piana (`0,0 mm²`).
   - **Strada 2 (`RBF` sul volto di Rodin) è stata scartata come *terribile*:** pur azzerando l'errore 2D su naso/bocca, stirare una mesh scultorea con `RBF` su 10 landmark ha deformato naso e bocca in modo innaturale (*uncanny*) e aggiunto un orecchino sproporzionato. **Regola durevole:** mai usare deformazioni `RBF` cieche su volti scultorei ad alta densità; validare solo interventi non-distruttivi (taglio base piana, cancellazione armonica di micro-rilievi isolati).
   - **Strada 1 (`VLM-Local`)** ha mantenuto bene le forme globali e ha migliorato nettamente basetta e rocce rispetto a `P1+P2`, ma conserva **due limiti gravi**: il **volto piatto/inespressivo con calotta superiore che tende ad allargarsi** (ereditato da `Direct3D-V3` single-view) e le **mani sulla corda sbagliatissime**.
   - **Strada 3 (`VLM-Blueprint`)** è la soluzione strutturale più pulita (corde elicoidali, luna analitica, basetta CAD, rocce sfaccettate e `.3mf` 4-colori nativo per Snapmaker U1), ma eredita anch'essa la piattezza e la mancanza di profondità del volto locale.
2. **Ispessimento cieco `dfam_thicken_thin_zones` scartato:** spingere i vertici lungo la normale su micro-solchi concavi (occhi/capelli/mento) crea auto-intersezioni e cicatrici; gli spessori critici vanno garantiti parametricamente o verificati nello slicer reale.
3. **Bug CLI Snapmaker Orca 2.4.2 scoperto e risolto:** passare `--export-3mf <path>` su Windows causa crash `0xC0000005`; `src/u1tools/slice.py` ora esegue retry automatico senza `--export-3mf` leggendo `plate_1.gcode` e validandolo fino a `Z = 149,96 mm`.
4. **Confronto stato dell'arte 2026 (`blender-mcp` / community):** i workflow virali `LLM + Blender` non scolpiscono volti via Python — integrano **Hyper3D Rodin** (oltre a Sketchfab/PolyHaven) per il nucleo organico e usano l'LLM come regista tecnico in loop visivo. I test di tuning locale avanzato (parametri, framing VLM, FFT de-striping, maschere mani e ROI testa 1:1) proseguono in [ESITO_TUNING_LOCALE_RTX3090.md](ESITO_TUNING_LOCALE_RTX3090.md).

## 5. Note e Commenti dell'Utente

- *Commento registrato dopo ispezione visiva (24/12/2026):* «Input vs Rodin Raw rimane sicuramente la strada più bella. Strada 1 ha mantenuto meglio le forme globali ma il viso è pessimo (la punta della testa tende ad allargarsi) e le mani sulla corda sono sbagliatissime. Strada 2 è terribile. Strada 3 è quasi decente sulle parti della statuina, ma il volto manca di profondità ed è inespressivo. Rodin Gen-2.5 + LLM resta una combinazione valida; prima della chiusura verificare il margine di miglioramento in locale cambiando parametri e pre-processing VLM su `donna_nera_oro` e altalena.»
