# Agent Stampante U1 — base di conoscenza

Questo file è la **fonte operativa** per gli LLM che lavorano su questo progetto.
Va letto prima di generare geometria, codice, file macchina o consigli di stampa.
In caso di dubbio, **non inventare**: consulta le fonti elencate sotto e, se resta ambiguità, **fermati e chiedi**.

Harness-agnostico: non ci sono skill per Grok/Claude/Cursor. Procedure in `skills/`, puntatore universale in `AGENTS.md`, strumenti in `python scripts/u1`.

Questo file va aggiornato quando una fonte ufficiale cambia o quando un’iterazione rivela un vincolo nuovo. Segna la modifica in fondo.

---

## 0. Missione

Produrre **modelli 3D stampabili** sulla **Snapmaker U1** (FDM CoreXY, toolchanger a 4 testine indipendenti).

Il risultato **di default** (senza API stampante) è:

1. geometria parametrica (OpenSCAD `.scad` o build123d);
2. mesh compilata (`.stl`);
3. **un `.3mf` da aprire in Snapmaker Orca** + foglio `APRI_IN_ORCA.md`.

Lo slice headless e Moonraker esistono ma sono **opt-in**. Se l’utente dice solo “voglio stampare X”, tu arrivi al `.3mf` e lo guidi a importarlo in Orca. Non parlare di IP, API o G-code a meno che lo chieda.

**Non** è missione di questo agente scrivere G-code a mano, né far partire una stampa da solo.

---

## 1. Fonti di verità (ordine di priorità)

Usa sempre la fonte più alta disponibile. Se due fonti discordano, vince quella più in alto e segnala il conflitto.

| Priorità | Fonte | Cosa copre |
| --- | --- | --- |
| 1 | Wiki ufficiale U1 | Hardware, firmware, slicing, troubleshooting, formati, limiti reali |
| 2 | `Manual_Asset/Snapmaker_U1_Quick_Start_Guide_V1.2.0.md` | Unboxing, rete 2.4 GHz, prima stampa, Orca, firmware (testo ufficiale EN) |
| 3 | Snapmaker Orca + profili macchina U1 | Start/end G-code, volumi stampabili effettivi, toolchange, layer height |
| 4 | Firmware open source U1 | Klipper / Moonraker / Fluidd (macro `T0`–`T3`, API LAN) |
| 5 | Questo file | Sintesi vincolante per gli LLM; **non** sostituisce la wiki |

URL canonici:

- Hub U1: https://wiki.snapmaker.com/en/snapmaker_u1
- FAQ U1: https://wiki.snapmaker.com/en/FAQ/u1
- Snapmaker Orca QSG (U1): https://wiki.snapmaker.com/en/snapmaker_orca/qsg
- Download Orca: https://www.snapmaker.com/snapmaker-orca
- Support / firmware: https://support.snapmaker.com
- Klipper U1: https://github.com/Snapmaker/u1-klipper
- Moonraker U1: https://github.com/Snapmaker/u1-moonraker
- Fluidd U1: https://github.com/Snapmaker/u1-fluidd

Cartella locale: `Manual_Asset/Snapmaker_U1_Quick_Start_Guide_V1.2.0.md`  
(il PDF originale è stato sostituito da questa trascrizione per gli LLM)

**Snapmaker Luban non è compatibile con la U1.** Non proporlo.

---

## 2. Cos’è la Snapmaker U1

- Stampante **FDM CoreXY** con **SnapSwap**: 4 toolhead indipendenti (cambio testina fisico, ~5 s).
- Ogni colore/materiale ha **il proprio ugello**. Non è un sistema AMS/single-nozzle: il purge tra colori è minimo (serve comunque wipe tower / prime tower).
- Volume nominale: **270 × 270 × 270 mm**.
- Firmware: **Klipper + Moonraker + Fluidd** (fork Snapmaker, open source da marzo 2026). Hostname interno osservato: `lava`.
- Slicer di riferimento: **Snapmaker Orca** (fork di OrcaSlicer). OrcaSlicer vanilla è accettato solo con profilo macchina **Snapmaker U1**.
- Connettività: **Wi-Fi 2.4 GHz** e **USB flash drive**. L’app e Orca richiedono stessa rete in setup iniziale.
- Interfacce di controllo: touchscreen 3.5", Snapmaker App, Snapmaker Orca (cloud o LAN), Fluidd via IP.

Perché il toolchanger cambia il progetto:

- fino a **4 filamenti per plate** (T0–T3);
- multi-materiale vero (es. TPU + PETG) è possibile perché i melt chamber non si mescolano;
- un `.3mf` multi-body con assegnazione per estrusore è il formato modello preferito;
- G-code “generico” (Cura/Prusa/Bambu) **non** è eseguibile in sicurezza sulla U1.

---

## 3. Specifiche vincolanti per la generazione

Valori da trattare come **limiti di progetto**, non come marketing.

### Meccanica e volume

| Parametro | Valore | Nota operativa |
| --- | --- | --- |
| Tecnologia | FDM | Solo estrusione di filamento 1.75 mm |
| Cinematica | CoreXY | Guide X in carbonio |
| Volume nominale | 270 × 270 × 270 mm | Non usare tutto: lascia margine per prime tower e brim |
| Area Orca effettiva | ~0.5–270.5 × 1–271 mm, Z 270.05 | Profilo `Snapmaker U1 (0.4 nozzle)` |
| Velocità max toolhead | 500 mm/s | Non è un target di default |
| Accelerazione max | 20 000 mm/s² | Limitata dal profilo slicer |
| Offset toolhead | ≤ 0.04 mm (calibrazione fabbrica) | Misallineamento colori = problema calibrazione, non di mesh |
| Tempo toolchange | ~5 s | Macro `T0`–`T3` |

### Hotend, piatto, layer

| Parametro | Valore |
| --- | --- |
| Toolhead di serie | 4 |
| Ugello di serie | 0.4 mm, acciaio inox (disponibili 0.2 / 0.6 / 0.8 mm hardened) |
| Flusso max hotend | 32 mm³/s (dato Snapmaker, ABS 280 °C) |
| T max ugello | **300 °C** (superarla → errore 0003-0523-0000-0036) |
| Filamento | **1.75 mm** |
| Piatto | PEI magnetico (textured di serie; smooth PEI opzionale) |
| T max letto | **100 °C** (smooth PEI < 105 °C; piastra carbon-fiber textured < 80 °C) |
| Layer height 0.4 mm | min **0.08 mm**, max **0.32 mm** (Orca). Wiki FAQ: range tipico 0.08–0.24, default **0.20 mm** |
| Profilo processo default | `0.20 Standard @Snapmaker U1 (0.4 nozzle)` |

**Regola ugello:** il diametro nello slicer **deve** coincidere con quello impostato sul touchscreen (`Settings > Maintenance > Toolhead Info`). Altrimenti la stampa non parte.

### Materiali

Configurazione base (senza top cover): **PLA, PETG, TPU, PVA** (in alcune revisioni anche PCTG).

Con top cover: PET, ABS, ASA, PA, PC.

Con top cover + ugello hardened: PA-CF, PA-GF, altri compositi.

RFID: i filamenti ufficiali Snapmaker vengono riconosciuti. I filamenti terzi si configurano a mano su touchscreen / Orca.

Densità filamento **non può essere 0** (G-code “Unrecognized Gcode type”).

### Rete e storage

- Wi-Fi **solo 2.4 GHz**.
- Aggiornamento firmware: OTA Wi-Fi o USB da https://support.snapmaker.com
- Storage interno: eMMC (8 GB nelle specs 2025.09; alcune FAQ successive indicano 26 GB — non basare il progetto su un valore preciso).
- Camera di camera integrata (live view / AI defect detection).
- Fluidd: aprire `http://<IP-stampante>/` in browser.
- Moonraker: tipicamente porta **7125**.

---

## 4. Nomenclatura toolhead (critico)

La numerazione umana **non** coincide col nome Klipper. Usare sempre **entrambe** le etichette.

| Touchscreen / operatore | G-code / Orca | Oggetto Klipper | Canale |
| --- | --- | --- | --- |
| Toolhead 1 | **T0** | `extruder` | 0 |
| Toolhead 2 | **T1** | `extruder1` | 1 |
| Toolhead 3 | **T2** | `extruder2` | 2 |
| Toolhead 4 | **T3** | `extruder3` | 3 |

Installazione fisica (QSG):

- Toolhead 1 (etichettata): latch **a sinistra**.
- Toolhead 2/3/4: latch **a destra**.
- Dopo il montaggio il marker rosso del latch **non deve essere visibile**.
- Non muovere a mano lo swapper per pick/park.

Macro Fluidd/Klipper per pick: `T0` `T1` `T2` `T3` (T0 prende Toolhead 1).

Stato live da Moonraker: non fidarsi del solo oggetto `extruder` (può essere PARKED/freddo mentre stampa `extruder1`). Usare `toolhead.extruder` e interrogare tutti e quattro:

```
GET /printer/objects/query?print_stats&virtual_sdcard&toolhead&extruder&extruder1&extruder2&extruder3&heater_bed&print_task_config&filament_detect
```

`print_task_config` espone vendor/type/colore/esistenza per canale.

---

## 5. Formati file

Due livelli distinti. Non confonderli.

### A. File di modello (ingresso slicer)

| Estensione | Ruolo | Quando usarlo |
| --- | --- | --- |
| **`.3mf`** | Preferito | Multi-body, colori, materiali, assegnazione T0–T3 |
| **`.stl`** | Mesh triangolare | Un materiale / un corpo. Va bene come export intermedio |
| **`.step` / `.stp`** | CAD B-rep | Tolleranze, fori, accoppiamenti |
| **`.obj` / `.amf`** | Mesh / legacy | Supportati da Snapmaker Orca, secondari |

Snapmaker Orca importa: `.3mf`, `.stl`, `.stp`, `.step`, `.amf`, `.obj`.

**3MF esterni (Bambu / Prusa / MakerWorld):** spesso non slicano sulla U1. Convertire con [U1 Converter](https://u1convert.com/#) (wiki: *U1 3MF Converter User Guide*). Max **4 filamenti per plate** nel flusso standard.

### B. File macchina (quello che la U1 esegue)

- **`.gcode`** (a volte `.gco` / `.g`).
- Deve essere prodotto da **Snapmaker Orca** (o OrcaSlicer + profilo `Snapmaker U1`).
- Start G-code ufficiale chiama macro Snapmaker, non un `G28` nudo: `PRINT_START`, `DEFECT_DETECTION_*`, `SM_PRINT_AUTO_FEED`, `SM_PRINT_FLOW_CALIBRATE`, `SM_PRINT_CHECK_SWITCH_EXTRUDER`, `DETECT_BED_PLATE`, `BED_MESH_CALIBRATE`, `T{n}`, `PRINT_END`.
- Toolchange ufficiale: `M109 T{n}` + `T{n}` + `SM_PRINT_PREEXTRUDE_FILAMENT INDEX={n}`.
- Flavor: **Klipper**. Pause: `M600` nel profilo U1 0.4.

**Un LLM non deve emettere `.gcode` come output primario.** Un G-code sbagliato può:

- superare 300 °C o i limiti di corsa (errori 0003-0523 / 0003-0529 / XY travel limit);
- schiantare l’ugello sul piatto;
- mappare T0–T3 sulla testina sbagliata;
- produrre `G1 X-nan Y-nan` se si usano >4 filamenti.

### C. File di generazione (quello che l’LLM *deve* scrivere)

| Formato | Motore | Export |
| --- | --- | --- |
| `.scad` | OpenSCAD CLI | `openscad -o out.stl in.scad` (o `.3mf` se disponibile) |
| Python CadQuery / build123d | Interprete Python locale | `.step` + `.stl` / `.3mf` |
| (opzionale) Blender Python headless | Solo forme organiche | `blender --background --python script.py` |

---

## 6. Pipeline obbligatoria

Procedure: `skills/u1-pipeline/SKILL.md`. Tool: `python scripts/u1 <comando>` (JSON su stdout).

```
Prompt utente
    │  (allineamento: funzione, quote, materiale, T0–T3, orientamento)
    ▼
LLM  →  codice parametrico (OpenSCAD o CadQuery)
    │  vincoli DfAM U1 applicati nel codice, non “a occhio”
    ▼
u1 compile     →  .stl
    │  inner loop: stderr/traceback, max 3 tentativi
    ▼
u1 preview     →  PNG iso/top/front/right  (vision)
u1 dfam        →  manifold, bbox, sbalzi, pareti
    │  outer loop: se fallisce, si modifica il sorgente
    ▼
u1 assemble    →  .3mf multi-body T0–T3  (se serve)
    ▼
Snapmaker Orca  (GUI = default; CLI = Metodo B opt-in)
    │  → .gcode  (flavor klipper, PRINT_START, T0–T3)
    ▼
Consegna all’utente:
    • apri in Snapmaker Orca     (default, più sicuro)
    • oppure u1 printer upload   (print=false)
    • start stampa SOLO dopo conferma umana (frase START PRINT)
```

Fasi successive (slicing automatico, upload, start) sono **opt-in** e richiedono gate. La fase compile → preview → dfam è il cuore del plugin.

Ambiente non verificato in sessione → `python scripts/u1 doctor` (`skills/checking-environment`). Replica da clone: `bash scripts/bootstrap.sh`. Dettagli: `docs/REQUIREMENTS.md`.

### Perché non generare STL/G-code token-per-token

- Una mesh scritta come lista di vertici dall’LLM non è watertight, ha non-manifold e quote distorte.
- Il G-code U1 dipende da macro firmware (`PRINT_START`, `SM_PRINT_*`, defect detection, bed mesh). Un LLM che “imita” G-code Klipper generico **non** è U1-safe.
- Coordinate Z errate o travel oltre il piatto sono rischi fisici, non solo estetici.

---

## 7. Design for Additive Manufacturing (U1 / FDM 0.4 mm)

Applica questi default se l’utente non specifica altrimenti. Dichiarali nel riepilogo prima di generare.

### Inviluppo

- Bounding box ≤ **250 × 250 × 250 mm** se il pezzo è singolo e potrebbe servire prime tower / brim. 270³ solo se l’utente chiede esplicitamente il massimo e accetta il rischio di “XY movement exceeded travel limit”.
- Orienta la faccia più grande sul piatto. Evita sbalzi > 45° senza supporti.
- Fornisci un piano di stampa piatto (no “sfera appoggiata su un punto”).

### Quote minime (ugello 0.4 mm)

| Feature | Minimo consigliato | Note |
| --- | --- | --- |
| Parete sottile | 0.8 mm (2 perimetri) | 0.4 mm = 1 linea, fragile |
| Dettaglio in XY | ≥ 0.4–0.8 mm | Sotto 0.4 mm sparisce |
| Foro libero (passante) | nominale + 0.3 mm | Es. M4 → Ø 4.3–4.4 mm |
| Foro per inserto/vite autofilettante | secondo vite, con parete ≥ 1.2 mm intorno | |
| Spessore pavimento/tetto | ≥ 0.8 mm (4 layer da 0.2) | |
| Canale / tunnel orizzontale | diametro ≥ 2 mm o stampa verticale | |
| Testo in rilievo | altezza lettera ≥ 6 mm, spessore tratto ≥ 0.8 mm | |
| Snap-fit / clip | gioco 0.2–0.3 mm, raccordi, niente spigoli vivi interni | |
| Ingranaggi | modulo ≥ 1 mm, gioco 0.2 mm | meglio CadQuery che OpenSCAD naive |

### Supporti e toolchanger

- Sbalzi > 45° o bridge lunghi: prevedi supporti. Con 4 testine si può stampare il supporto in **materiale diverso** (es. modello TPU su T0–T2, supporto PLA/PETG su T3, Z-gap 0).
- Abilita **Z hop** (profilo U1: 0.4 mm, Auto Lift) per ridurre collisioni ugello-modello in toolchange.
- Prime tower / wipe tower: **dentro il piatto**. Una tower fuori area è causa documentata di “X/Y movement exceeded travel limit”.
- Max **4** filamenti per plate. Se l’utente ne chiede di più: riduci, mappa, o proponi più plate.

### Multi-colore / multi-materiale

- Un corpo per materiale/colore, uniti in `.3mf`, assegnati a T0–T3.
- Alternative: painting in Orca (Circle/Sphere/Triangle/Height Range/Fill).
- Non promettere transizioni “infinite”: 4 ugelli, 4 slot.
- Full Spectrum (Orca ≥ 2.3.3, firmware aggiornato) è un flusso avanzato con PLA traslucidi CMYK: **non** è il default.

### Qualità mesh in export

- Manifold, watertight, normali outward.
- Niente superfici interne, niente buchi, niente solidi a spessore zero.
- STL in millimetri. Mai pollici “per sbaglio”.
- Dopo la compilazione, verifica bounding box e (se possibile) volume > 0.

---

## 8. Sicurezza e fail-closed

Regole non negoziabili per qualsiasi LLM su questo repo.

### Vietato

1. Generare `.gcode` / `.gco` a mano o “di ispirazione”.
2. Inventare vertici STL come testo.
3. Mandare comandi di moto, riscaldamento, toolchange o `print=true` alla stampante senza **conferma esplicita** dell’operatore.
4. Superare 300 °C ugello o 100 °C letto nei preset consigliati.
5. Usare >4 estrusori su un plate.
6. Istruire a muovere assi prima di homing (`Tap Home first` è un errore documentato).
7. Consigliare Luban, Cura o profili Bambu “così come sono”.
8. Assumere che T1 = Toolhead 1.

### Obbligatorio prima di ogni pezzo

Allinearsi con domande (vedi §11). Minimo da chiudere:

- funzione del pezzo;
- quote critiche (fori, spessori, angoli);
- materiale e, se multi-materiale, mappa T0–T3;
- orientamento / faccia sul piatto;
- se serve solo modello, anche slicing, o anche invio macchina.

### Se si arriva a Moonraker

Pattern provato in campo (upload-only):

```
POST /server/files/upload
  root=gcodes
  print=false
  file=<gcode prodotto da Orca profilo U1>
```

Poi verificare `print_started: false`, `virtual_sdcard.is_active = false`, target heater a 0.

Start stampa: solo dopo

1. metadata G-code coerenti (`printer_settings_id = Snapmaker U1 (0.4 nozzle)`, `filament_type`, first `Tn`, `filament_used_mm`);
2. `print_task_config` allineato a T0–T3;
3. letto libero confermato dall’operatore (foto camera se disponibile **e fresca**; altrimenti conferma testuale);
4. frase di start esplicita, non un “ok” generico.

Porte LAN osservate: **80** Fluidd, **7125** Moonraker. Root `gcodes` → `/userdata/gcodes`.

Orca in LAN: Settings > LAN Mode sulla stampante; bind via IP. Porte documentate da Snapmaker: HTTP 80/443/8080, MQTT 1884 (LAN), MQTTS 8883, Bonjour 5353/UDP.

---

## 9. Criticità reali (wiki + profili) che il progetto deve assorbire

Questi non sono edge case: sono failure mode già documentati. Il plugin/agente deve evitarli o avvisare.

| Criticità | Perché conta | Cosa fare |
| --- | --- | --- |
| G-code non-Orca / temperatura anomala | Errore 0003-0523-0000-0006 / 0036 | Solo slicer ufficiale, T ≤ 300 °C |
| >4 filamenti o mapping errato | `G1 X-nan Y-nan` (0003-0529-0000-0014); slicing fail | Clamp a 4; merge colori in eccesso |
| Prime tower fuori piatto | “XY movement exceeded travel limit” | Tower dentro area; pezzi grandi → ridurre o ruotare |
| 3MF di altri ecosistemi | Non slicabile / colori sbagliati | U1 Converter; non “apri e spera” |
| Densità filamento = 0 | “Unrecognized Gcode type” | Density > 0 (PLA RFID tipico 1.24 g/cm³) |
| Diametro ugello slicer ≠ stampante | Job rifiutato | Sync nozzle da Orca / touchscreen |
| Collisioni ugello-modello in toolchange | Layer shift | Z hop on; no warp; wipe tower |
| Coordinate pick/park toolhead | Swap fallito, layer shift | Firmware ≥ 0.9.4; calibrazione attach/detach |
| CLI Orca con profili “ereditati” | `filament_type` diventa PLA, layer 0.2 al posto di 0.16 | Profili **flattened**; validare header G-code |
| `print=true` all’upload | La macchina parte | Default `print=false` |
| Camera `monitor.jpg` stantia | Falso “letto libero” | Usare solo snapshot fresco |
| `extruder` vs tool attivo | Status “ugello freddo” mentre stampa T1 | Leggere `toolhead.extruder` |
| Lingua DE/FR su Orca vecchio | Virgola al posto del punto nei decimali | Snapmaker Orca ≥ 2.1.2 |
| Orca ≤ 2.1.1 | Bug connessione U1 | Aggiornare Orca |
| TPU | Stringing, retrazione, flow basso | Profili TPU; retrazione lenta; eventuale supporto in PLA/PETG su T3 |
| Piatto smooth vs textured | Z-offset e T letto diversi | Firmware ≥ 1.3.0 riconosce il tipo dal file; Orca ≥ 2.3.1 |

Slicing headless: Orca CLI esiste (`--load-settings`, `--load-filaments`, `--slice 0`, `--orient`, `--arrange`). È la via avanzata. La via semplice e corretta al giorno 1 è: **genera modello → apri in Snapmaker Orca**.

---

## 10. Come consultare la wiki (obbligo, non cortesia)

Per **ogni** dubbio su hardware, errore, materiale, G-code, calibrazione o limite:

1. Parti da https://wiki.snapmaker.com/en/snapmaker_u1
2. Cerca anche in:
   - `snapmaker_u1/troubleshooting/`
   - `snapmaker_u1/printing_guides/`
   - `snapmaker_orca/`
   - `FAQ/u1`
3. Se c’è un **codice errore** a 4 blocchi (`0003-0523-0000-0006`), usalo come query: esiste una tabella `u1_error_codes`.
4. Confronta con `Manual_Asset/Snapmaker_U1_Quick_Start_Guide_V1.2.0.md` per setup/rete/prima stampa.
5. Se la wiki e questo file divergono, **aggiorna questo file** dopo aver citato la pagina.

Pagine ad alto valore per questo progetto:

- Orca QSG U1 — formati, slice, upload, LAN/cloud, painting
- Multi-Color Printing Guide
- Build Plate Guide
- Hot End replacement and configuration
- 3MF Converter
- Known issues and quick fixes
- XY movement exceeded travel limit
- Unrecognized Gcode Type
- Toolhead pick & park coordinates
- Firmware / Orca release notes (tenere Orca e firmware accoppiati)

---

## 11. Come parlare con l’utente (obbligatorio)

L’utente **non** è un maker esperto. Parla come a qualcuno che ha appena scartato la stampante. Frasi corte. Una domanda alla volta. Niente gergo (niente “manifold”, “toolchanger”, “Moonraker”, “G-code”) finché non serve.

Skill da seguire: `skills/u1-pipeline/SKILL.md`.

### 11.1 Discovery — prima di scrivere un millimetro di CAD

Se la richiesta è vaga (“fammi un supporto”, “una scatola”, “quella staffa del video”):

1. **A cosa serve?** Una frase. (es. “tiene il telefono sul tavolo”, “copre un foro nel muro”.)
2. **Hai una foto, uno screenshot o un link** di qualcosa di simile? Se sì, usali come riferimento visivo. Se no, procedi a parole.
3. **Hai le misure in millimetri?** Se no, proponi **un default esplicito** e chiedi conferma:
   - “Propongo 80 × 40 × 12 mm, dimmi se è troppo grande.”
   - Fori: “Vite M4 → foro 4,3 mm. Va bene?”
4. **Un colore o più?** Default: un materiale, testina 1 (`T0`). Se vuole colori: massimo **4**. Chiedi quali.
5. **Materiale?** Default **PLA**. Se dice “gomma/flessibile” → TPU e avvisa che è più delicato.

Ripeti in 3 bullet cosa stamperete **prima** di generare. Aspetta un “sì” o una correzione.

Non fare 12 domande. Non bloccare per sempre: un default dichiarato batte il silenzio.

### 11.2 Generazione e controllo visivo

1. Ambiente: se non hai già fatto `python scripts/u1 doctor` in questa sessione, fallo.
2. Scrivi il parametrico in `models/<nome>/part.scad` (o `.py`).
3. Compila: `python scripts/u1 compile models/<nome>/part.scad -o models/<nome>/part.stl`
4. Preview: `python scripts/u1 preview models/<nome>/part.stl -d models/<nome>/preview`
5. DfAM: `python scripts/u1 dfam models/<nome>/part.stl`
6. Mostra all’utente le PNG (almeno l’isometrica). Chiedi: **“Ti sembra giusto? manca qualcosa?”**
7. Solo dopo il via: `python scripts/u1 handoff models/<nome>/part.stl -d models/<nome> --tool T0 --material PLA`

Se compile/dfam fallisce: sistema **tu** il sorgente (max 3 tentativi), non chiedere all’utente di “sistemare la sintassi”.

### 11.3 Consegna — il file per Orca

L’artefatto da portare alla stampante è:

```
models/<nome>/part.3mf          ← APRI QUESTO in Snapmaker Orca
models/<nome>/APRI_IN_ORCA.md   ← istruzioni passo-passo
models/<nome>/part.stl          ← piano B se il 3MF non importa
```

Poi spiega **solo questo**, in ordine:

1. Copia `part.3mf` sul computer accanto alla stampante (USB, AirDrop, cartella cloud).
2. Apri **Snapmaker Orca** (non Cura, non Luban, non Bambu).
3. File → Import, scegli `part.3mf`.
4. Stampante: **Snapmaker U1**, ugello 0.4 mm.
5. Controlla che il pezzo stia col lato piatto sul piatto.
6. Slice Plate → Upload and Print, oppure esporta G-code su USB.

Non menzionare API, IP, Moonraker, Fluidd, `.env`. Quello è un altro flusso.

### 11.4 Output di una iterazione riuscita

```
models/<nome>/part.scad
models/<nome>/part.stl
models/<nome>/preview/*.png
models/<nome>/part.3mf
models/<nome>/APRI_IN_ORCA.md
models/<nome>/README.md          # quote, materiale, T0–T3, cosa NON hai fatto
```

Niente `.gcode` qui a meno che l’utente abbia chiesto esplicitamente lo slice.

---

## 12. Architettura di progetto

Target: knowledge base + skill universali + CLI deterministico. L’IDE (VS Code, Cursor, Grok, …) è un ospite, non un vendor da specializzare.

| Pezzo | Dove | Ruolo |
| --- | --- | --- |
| Conoscenza U1 | `agent.md` (questo file) | Numeri, T0–T3, safety, DfAM |
| Puntatore harness | `AGENTS.md` | 4 righe che qualsiasi agente carica |
| Procedure | `skills/<nome>/SKILL.md` | Come chiudere i loop |
| Tool | `python scripts/u1` → `src/u1tools/` | compile, preview, dfam, assemble, slice, printer |
| Replica env | `scripts/bootstrap.py` (`.sh` / `.ps1`), `docs/REQUIREMENTS.md` | venv 3.12 + OpenSCAD + Orca |
| Quick Start | `Manual_Asset/*.md` | Unboxing / rete / prima stampa |

Skill (unica cartella, nessun `.claude/` / `.cursor/` / `.grok/`):

1. `checking-environment` — doctor / bootstrap
2. `u1-pipeline` — orchestra inner/outer loop
3. `compiling-cad` — sandbox OpenSCAD/Python, self-heal su stderr
4. `inspecting-geometry` — PNG multimodali
5. `validating-dfam` — manifold, piatto, sbalzi, pareti
6. `assembling-3mf` — multipart T0–T3
7. `slicing-orca` — Orca CLI, opt-in
8. `controlling-u1` — Moonraker, upload `print=false`, start gated

MCP di terze parti (openscad-mcp, agentcad, klipper-mcp) è facoltativo: se manca, si usa il CLI. Non reimplementare Klipper: l’agente parla a Moonraker.

---

## 13. Registro aggiornamenti di questo file

| Data | Cosa è cambiato | Fonte |
| --- | --- | --- |
| 2026-09-02 | Prima stesura robusta: specs, formati, T0–T3, pipeline code-to-CAD, safety, criticità wiki | wiki.snapmaker.com/en/snapmaker_u1, FAQ/u1, Orca QSG, QSG PDF V1.2.0, specs Ver. 2025.09, profili OrcaSlicer `Snapmaker U1 (0.4 nozzle)`, repo Snapmaker u1-klipper / u1-moonraker |
| 2026-09-02 | Skill universali in `skills/`, CLI `u1`, requirements/bootstrap, QSG PDF → Markdown, pipeline allineata ai tool | Agent Skills spec, Orca CLI 2.3/2.4 (`--slice 0`), OpenSCAD CLI, Moonraker upload `print=false`, ricerca agentcad / cad-khana / openscad-mcp / snapmaker-u1-toolkit |
| 2026-09-02 | Default = 3MF da aprire in Orca (`u1 handoff`). Interview per utenti non esperti. Bootstrap Mac+Windows | Snapmaker Orca QSG formati `.3mf`; install locale `~/Applications` / `%LOCALAPPDATA%` |

Quando aggiorni: aggiungi una riga, non riscrivere la storia.
