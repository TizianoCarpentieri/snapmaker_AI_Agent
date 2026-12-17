# Piano Operativo — Scultura Donna Nera e Oro (15 cm) su RTX 3090 + Snapmaker U1

Piano passo-passo verificato sulle documentazioni ufficiali (**Microsoft TRELLIS.2-4B**, **`pwilkin/trellis.cpp`**, **Snapmaker U1**, **Snapmaker Orca**) e allineato alla repo `snapmaker_AI_Agent` (`feature/artwork-pipeline`).

> **Come avviare l'agente stasera sulla RTX 3090:**
> Dopo `git pull`, chiedi al tuo agente:
> *"Leggi `AGENTS.md`, `PROJECT_INDEX.md` e `models/donna_nera_oro/PIANO_DONNA_NERA_ORO.md`. Verifica il PC (`u1 doctor` e `u1 route photo --views 3 --need-slice`), dimmi cosa manca prima di installare qualsiasi cosa e guidami fino al `.3mf` definitivo ad altissima qualità."*

> **Nota Git temporanea:** tutti gli 8 input clay (entrambi i set 360°) e questo piano sono tracciati temporaneamente sul branch `feature/artwork-pipeline` per trovarli subito con `git pull` sulla RTX 3090. Le cartelle `run_*`, i `.glb`, `.stl`, `.3mf` e `.gcode` generati restano esclusi da `.gitignore`. Prima di un eventuale merge su `main`, rimuovere `models/donna_nera_oro/` dal tracking se si vuole mantenere la repo pubblica priva di casi personali.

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
