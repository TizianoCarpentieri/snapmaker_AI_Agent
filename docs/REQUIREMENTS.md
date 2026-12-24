# Requirements — Ambiente Replicabile + Toolchain Universale

Obiettivo: da un clone fresco su **Windows, macOS o Linux**, un utente (anche non tecnico) e un LLM devono poter passare dall'idea alla stampa 3D in sicurezza senza indovinare path, flag o limiti macchina.

---

## 0. Contratto Harness-Agnostico

Nessuna cartella per-vendor (`.claude/`, `.cursor/`, `.grok/`):

| Artefatto | Ruolo |
| --- | --- |
| `AGENTS.md` | Unico file agente nella radice: gate prontezza/conferma e regole universali |
| `docs/KNOWLEDGE.md` + `printers/<id>.md` | Manuale operativo universale + scheda hardware della stampante attiva |
| `.u1/profile.json` *(locale, gitignored)* | Profilo stampante attivo (volume, ugello, estrusori, slicer, backend, autonomia 0/1/2) |
| `skills/<nome>/SKILL.md` | 13 procedure universali (inclusa `rodin-mcp`) |
| `python scripts/u1 …` | CLI deterministico JSON (funziona anche senza MCP) |

---

## 1. Tier di Prontezza (`u1 doctor`)

| Tier | Requisiti | Obbligatorio al clone? |
| --- | --- | --- |
| **core** | Python 3.12 in `.venv`, dipendenze `u1tools` e skill | Sì |
| **core_llm_cad_loop** | Core e OpenSCAD per SCAD oppure build123d per CAD Python | Solo CAD |
| **mesh_edit** / **mesh_voxel** | Trimesh e Manifold / anche scikit-image per voxel | Modifiche CPU / remesh |
| **ai3d_local** / **ai3d_local_multiview** | NVIDIA, CLI e pesi di forma, supporto `--view` per più viste | Solo inferenza locale |
| **ai3d_rodin_mcp** | Server MCP Hyper3D Rodin (`https://api.hyper3d.com/api/mcp`, OAuth) o `@hyper3d/cli` | Opt-in consigliato per organico / PC senza GPU |
| **ai3d_cloud** | Pacchetti separati e chiave fal configurata | Solo con consenso e fatturazione |
| **slicer_gui** | Almeno uno slicer rilevato (Snapmaker Orca / OrcaSlicer / Bambu Studio / PrusaSlicer / Cura) | No (puoi comunque esportare `.3mf` e spostarlo) |
| **slicing** | Slicer CLI (Orca / Snapmaker Orca / Bambu) **+** profili JSON **flattened** pronti (`u1 profiles sync`) | Solo per Livello 1 / 2 |
| **printer** | Backend `moonraker-u1` o `moonraker-generic` + host configurato | Solo per Livello 1 / 2 |

---

## 2. Software e Bootstrap

I wrapper `scripts/bootstrap.ps1` (Windows) e `scripts/bootstrap.sh` (macOS/Linux):
1. Installano `uv` se mancante (non richiedono Python di sistema né incappano nello stub Microsoft Store su Windows).
2. Lanciano `uv run --no-project --python 3.12 scripts/bootstrap.py`.
3. Creano `.venv` su **Python 3.12** e installano `-e ".[dev]"`. Aggiungi `--pack cad` per build123d, `--pack mesh-edit` per voxel. L'opzione è ripetibile. Gli ambienti esistenti conservano i pacchetti già installati.
4. Installano **OpenSCAD** risolvendo dinamicamente l'ultimo snapshot con fallback alla release stabile `2021.01` (usa `--skip-apps` per creare solo il `.venv` core senza app desktop, oppure `--skip-openscad` se vuoi installare solo uno slicer).
5. **Rilevano** tutti gli slicer già presenti sul sistema senza scaricare 200 MB a vuoto (usa `--install-slicer snapmaker-orca` o `--install-slicer orcaslicer` — eventualmente con `--skip-openscad` — per installarne uno solo su richiesta).
6. Scrivono `.env` correttamente (scommentando e aggiornando le chiavi esistenti).
7. `.vscode/settings.json` usa `python.venvPath` cross-platform così VS Code aggancia `.venv` sia su Windows sia su macOS/Linux.

---

## 3. Variabili d'Ambiente (`.env`)

Tutti i parametri principali possono vivere in `.u1/profile.json` (gestito da `u1 init` e `u1 profile set`). Le variabili `.env` restano supportate come override o credenziali:

| Variabile | Alias legacy U1 | Ruolo |
| --- | --- | --- |
| `PRINTER_HOST` | `SNAPMAKER_U1_HOST` | IP o hostname Moonraker |
| `PRINTER_PORT` | `SNAPMAKER_U1_PORT` | Porta Moonraker (default `7125`; vuota non causa crash) |
| `PRINTER_API_KEY` | `SNAPMAKER_U1_API_KEY` | API key Moonraker opzionale |
| `PRINTER_CAMERA_URL` | — | URL snapshot camera fresco |
| `OPENSCAD_PATH` | — | Override binario OpenSCAD |
| `BLENDER_BIN` | — | Binario opzionale per il rilevamento, nessuno script Blender richiesto |
| `U1_TRELLIS_BIN` | — | CLI trellis.cpp di fiducia alternativo, percorso assoluto. Viene eseguito con `--help` anche da doctor |
| `FAL_KEY` | — | Chiave facoltativa per fal.ai. Solo in ambiente o `.env` ignorato da Git |
| `SLICER_BIN` | `ORCA_SLICER_BIN` | Override binario slicer |
| `U1_ORCA_MACHINE` / `PROCESS` / `FILAMENT` | — | Profili flattened per `u1 slice` |

## 4. Pack su richiesta

Usa `python scripts/u1 setup-pack NOME --dry-run` per conoscere destinazione e impedimenti senza modifiche. Ripeti senza `--dry-run` per installare. `u1 doctor` e `u1 route` non scaricano modelli e non interrogano fornitori.

| Pack | Destinazione | Contenuto |
| --- | --- | --- |
| `core` | `.venv` | CLI, librerie CPU, anteprime mesh, DfAM, handoff |
| `cad` | `.venv` | build123d su Python 3.11–3.12. OpenSCAD è un'app separata gestita dal bootstrap |
| `mesh-edit` | `.venv` | scikit-image per marching cubes, Manifold. Niente CUDA, PyMeshLab o Blender richiesti |
| `ai3d-local` | `.venv-ai3d` | CLI nativo trellis.cpp, BiRefNet, DINOv3 e pesi TRELLIS.2, senza rete durante l'inferenza |
| `ai3d-cloud` | `.venv-ai3d` | worker Python 3.12 con rembg CPU, Pillow e requests, senza CUDA |

Il core chiama processi distinti. I pacchetti AI non importano build123d e non cambiano NumPy del core. Le immagini entrano come PNG, JPEG o WebP, con rotazione EXIF applicata. Il modello grezzo è un GLB autonomo, poi [mesh.py](../src/u1tools/mesh.py) normalizza l'asse verticale e le unità. Per integrare un altro motore estendi l'adattatore in [photo.py](../src/u1tools/photo.py), l'installer e il controllo di prontezza, restituendo lo stesso `raw.glb`. Mantieni i controlli CPU e i livelli di autonomia.

## 5. Collaudo Windows sulla RTX 3090

Usa possibilmente un clone in un percorso breve per la compilazione C++. Da PowerShell nella radice del clone aggiornato esegui i comandi seguenti.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1 --skip-vscode --pack mesh-edit
python scripts/u1 doctor
python scripts/u1 discover
python scripts/u1 setup-pack ai3d-local --dry-run
```

Verifica `nvidia.devices` (modello, driver e circa 24576 MiB), `cuda_toolkit.nvcc`, `blender` e `slicers_detected`. Un profilo Git ignorato sul PC di lavoro non configura il PC di casa. Se manca il profilo e la stampante è la U1 usa `python scripts/u1 init --preset snapmaker-u1`. Conserva un profilo già configurato. La prima prova resta al livello 0.

### Una foto, senza compilazione CUDA

Il [build precompilato v0.8.1](https://github.com/pwilkin/trellis.cpp/releases/tag/v0.8.1) per Windows e Linux x64 comprende il runtime CUDA 13.1. La [matrice di compilazione](https://github.com/pwilkin/trellis.cpp/blob/v0.8.1/.github/workflows/release.yml) include SM 86 nell'archivio `cuda`. Il file `cuda12` è destinato alle architetture precedenti. Verifica il [driver NVIDIA per CUDA 13](https://docs.nvidia.com/deploy/cuda-compatibility/minor-version-compatibility.html), ramo 580 o successivo, preferibilmente aggiornato. Il toolkit con nvcc non è richiesto da questa procedura. La build Windows è sperimentale.

Il download comprende circa 715 MB di archivio e 10,35 GB di [pesi GGUF](https://huggingface.co/ilintar/trellis2-gguf/tree/b351a711f70feb136c98297c501a69b28586e594). Lascia spazio aggiuntivo per estrazione, cache e modelli. Le dimensioni e gli SHA-256 sono fissati in [trellis.py](../src/u1tools/trellis.py). L'installer verifica anche i file in cache e può riprendere i download interrotti. Doctor controlla dimensioni e CLI, senza rileggere 10 GB né eseguire inferenza.

```powershell
python scripts/u1 setup-pack ai3d-local
python scripts/u1 route photo
python scripts/u1 photo front.jpg --height-mm 120 --resolution 512 -d models/prova512
python scripts/u1 photo front.jpg --height-mm 120 --resolution 1024 -d models/prova1024
```

Usa una foto reale al posto di `front.jpg`. Controlla `preview` e `dfam.json`, confronta anche retro e fondo. In caso di errore di geometria riparti da `models/prova1024/ai3d/raw.glb`. Dopo approvazione visiva usa `python scripts/u1 handoff models/prova1024/part.stl -d models/prova1024`. La qualità artistica e i tempi reali dipendono dal soggetto e dalla stampa.

### Tre o quattro viste

La release precompilata indicata sopra non accetta `--view`. Lo script compila [la revisione multi-vista fissata](https://github.com/pwilkin/trellis.cpp/tree/6b9d57fb556641497e5b1e09a4b6b021e9c551c5) con Git, CMake, Ninja, CUDA Toolkit con nvcc e compilatore C++ compatibile. Su Windows usa una **Developer PowerShell x64 di Visual Studio** con MSVC e Windows SDK. Su Linux usa un compilatore C++ compatibile con nvcc. L'installer segnala i prerequisiti assenti. Puoi anche indicare una build già pronta tramite `U1_TRELLIS_BIN`. Il controllo `--help` deve esporre `--view`, `--no-texture` e `--require-gpu`.

```powershell
python scripts/u1 setup-pack ai3d-local --multiview --dry-run
python scripts/u1 setup-pack ai3d-local --multiview
python scripts/u1 route photo --views 4
python scripts/u1 photo front.png right.png back.png left.png --height-mm 140 --keep-parts -d models/scultura
```

Le viste sono ordinate a 0°, 90°, 180°, 270°. Per tre viste ometti l'ultima. Controlla i corpi con `mesh inspect` e separa quelli intenzionali con `mesh split`. Ogni esecuzione usa una directory dedicata per proteggere i risultati precedenti.

### Cloud facoltativo e licenze

`u1 setup-pack ai3d-cloud` installa solo le librerie. Configura `FAL_KEY` privatamente. Al primo ritaglio di un'immagine opaca rembg scarica ISNet in `.venv-ai3d/rembg`. Verifica prezzi, conservazione dei dati e diritti sulle foto prima di autorizzare il lavoro. Con `--engine fal-meshy --allow-paid-cloud` i ritagli vengono inviati a fal.ai per Meshy v6 [singola foto](https://fal.ai/models/fal-ai/meshy/v6/image-to-3d/api) o [multi-vista](https://fal.ai/models/fal-ai/meshy/v6/multi-image-to-3d/api). Texture e PBR sono disattivati. Non viene promesso l'azzeramento della conservazione. Dopo un'interruzione controlla lo storico prima di ripetere una richiesta. Nessuna chiamata a pagamento durante i test automatici.

La licenza della repository non copre automaticamente modelli o servizi. Verifica [TRELLIS.2](https://github.com/microsoft/TRELLIS.2), [trellis.cpp](https://github.com/pwilkin/trellis.cpp), [DINOv3](https://github.com/facebookresearch/dinov3/blob/main/LICENSE.md) e [BiRefNet](https://huggingface.co/ZhengPeng7/BiRefNet). Le licenze Community [Hunyuan3D 2.0](https://github.com/Tencent-Hunyuan/Hunyuan3D-2/blob/main/LICENSE) e [2.1](https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1/blob/main/LICENSE) escludono l'UE dal territorio concesso, anche per prove personali. Nessun peso viene redistribuito.

**Stato collaudo sul campo (2026-12-20 — RTX 3090 24 GB, driver `610.88`, Windows):**
- **Verificati:** installazione/rilevamento Snapmaker Orca v2.4.2 (`snapmaker-orca.exe`), profili flattened U1 (`u1 profiles sync` con supporto BOM `utf-8-sig`), slicing reale CLI + GUI Snapmaker Orca 2.4.2, esportazione `.3mf` nativo 2.4.2 riproducibile tra PC, validazione G-code a piena altezza (`u1 check-gcode` con `M83`/`G90`/`E.xxxx`/`G2-G3`) e confronto varianti (`u1 compare-slices`), compilazione Windows multi-vista `trellis-cli.exe` + `post-replay.exe` (`6b9d57fb`, CUDA 13.5 + VS 2022 BuildTools, SM 86), iniezione automatica CUDA PATH da registro (`trellis.runtime_env`), audit cutout `BiRefNet --bg-only`, inferenza locale **TRELLIS.2** Single-View (`512`/`1024`/`1536`) e Multi-View `MV3`/`MV4` (`1024`, `--band 1`, `--view PATH:AZ:EL`, `--refine-mesh`), **Pixal3D** (`1024`/`1536`, `--fov`, gestione nativa frame Y-up `.post`), **Direct3D-V3** (`1024`, puro e `--coarse-mesh`, tetto sicuro `--d3d-max-tokens 56000 < 65535`), solidificazione lossless + livellamento SVD 36 settori (`u1 mesh solidify --level-tilt`) e decimazione GPU/C++ QEM via `post-replay` OBJ (`--target-faces`), tutto senza OOM sui 24 GB VRAM.
- **Note tecniche:** in upstream `post_replay.cpp:206` la somma di 4 `fread()` viene valutata da destra a sinistra da MSVC `/O2` (`rc=1` sui `.post`), per cui la QEM passa dal formato OBJ puro (`decimate_qem_obj`, con fallback watertight senza semplificazione greedy). Verificare sempre la licenza dei pesi addizionali (`Pixal3D`, `Direct3D-V3` MIT; Hunyuan3D 2.0/2.1 escluso in UE). I benchmark di caso studio sono indicizzati in `PROJECT_INDEX.md`.
- **Ancora aperto al collaudo:** `--multiview` a `1536` e sweep ad alto numero di step (`30–50`), pre-processing fotografico anti-layer-line FDM + normal maps (`Hi3DGen` / `StableNormal` / 2DGS-NeuS2), API cloud `fal-meshy` reale opt-in e stampa fisica su macchina. Mantieni privati input e credenziali.
