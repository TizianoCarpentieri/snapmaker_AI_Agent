# Agent Stampante 3D — Base di Conoscenza Universale

Questo file è la **fonte operativa universale** per qualsiasi LLM che lavora su questo progetto.
Va letto prima di generare geometria, codice CAD, file slicer o comandi macchina.
In caso di dubbio, **non inventare**: consulta la scheda hardware della stampante attiva (`printers/<id>.md`), il profilo attivo (`.u1/profile.json`) e le fonti ufficiali; se resta ambiguità, **fermati e chiedi**.

Harness-agnostico: nessuna cartella per-vendor (`.claude/`, `.cursor/`, `.grok/`). Puntatore universale in `AGENTS.md`, procedure in `skills/`, profili macchina in `printers/`, CLI deterministico in `python scripts/u1`.

---

## 0. Missione e Architettura Multi-Stampante

Portare un utente — anche alla sua prima stampa 3D — da un'idea in linguaggio naturale a un **modello 3D parametrico, verificato e stampabile in sicurezza** su:

1. **Snapmaker U1** (supporto completo: 4 toolhead indipendenti `T0`–`T3`, `moonraker-u1`, `print_task_config`, `filament_detect`, Snapmaker Orca) → scheda: [`printers/snapmaker_u1.md`](printers/snapmaker_u1.md).
2. **Qualsiasi stampante Klipper / Moonraker** (Voron, Creality K1/K2/Ender-3 V3, Elegoo Neptune 4, QIDI, Sovol, …) con discovery dinamico degli oggetti Klipper (`moonraker-generic`) → scheda: [`printers/klipper_generic.md`](printers/klipper_generic.md).
3. **Qualsiasi stampante FDM in modalità Slicer-First** (Bambu Lab, Prusa, Marlin, Snapmaker Artisan/J1/A-series, ecc.) con `.3mf` standard conforme 3MF Core (colori `#RRGGBB` + `Metadata/model_settings.config`) e parametri DfAM personalizzati → scheda: [`printers/fdm_generic.md`](printers/fdm_generic.md).

Tutti i vincoli numerici di macchina (volume piatto `bed_mm` / `safe_bed_mm`, ugello `nozzle_mm`, numero estrusori, T max ugello/letto, slicer, backend di rete, livello di autonomia) risiedono nel profilo locale **`.u1/profile.json`** e vengono letti automaticamente dal CLI (`u1 dfam`, `u1 assemble`, `u1 handoff`, `u1 open`, `u1 slice`, `u1 check-gcode`, `u1 printer`).

---

## 1. Tre Livelli di Autonomia (Opt-in Progressivo)

Il livello di autonomia è configurato in `.u1/profile.json` (`autonomy_level`) e **applicato direttamente dal codice Python** (non solo dal prompt):

| Livello | Modalità | Cosa produce / esegue | Chi avvia la stampa |
| --- | --- | --- | --- |
| **Livello 0** *(default rapido)* | **Slicer-First** | `.scad` → `.stl` → preview PNG → `dfam` → `part.3mf` (anche multicolore) + istruzioni + `u1 open` | L'utente clicca *Slice* e *Print* nello slicer |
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

Due livelli distinti — non confonderli mai:
- **Modello (generato dall'LLM via codice parametrico):** `.scad` (OpenSCAD default) o `.py` (build123d/CadQuery su Python 3.11–3.12) → compilato in `.stl` → impacchettato in **`.3mf`** (con colori `#RRGGBB` e `Metadata/model_settings.config`).
- **Macchina (prodotto solo dallo slicer con profili flattened):** `.gcode` / `.gcode.3mf`, sempre validato da `u1 check-gcode`.

**Un LLM non deve mai scrivere `.gcode` a mano né inventare vertici STL come testo.**

```text
Richiesta utente
    │  (se manca .u1/profile.json → configuring-printer: discover + init)
    │  (allineamento semplice: funzione, foto/link, mm, colori, materiale)
    ▼
LLM → codice parametrico (models/<nome>/part.scad o part.py)
    ▼
u1 compile       → .stl                  (inner loop su stderr, max 3 tentativi)
u1 preview       → PNG iso/top/front/right (controllo visivo)
u1 dfam          → watertight, piatto, sbalzi, pareti minime deterministiche
    │  outer loop: se fallisce o forma errata, modifica il sorgente (max 3)
    ▼
u1 handoff       → part.3mf + card personalizzata per lo slicer attivo (+ .stl backup)
    │
    ├─ Livello 0 → u1 open part.3mf (oppure consegna file + guida semplice)
    ├─ Livello 1 → u1 slice (auto-check G-code + riepilogo umano) → u1 printer upload (print=false)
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
models/<nome>/part.scad            # sorgente parametrico (o part.py)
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
| Puntatore harness | `AGENTS.md` | Contratto universale per qualsiasi LLM |
| Conoscenza universale | `agent.md` | Regole DfAM, dialogo, livelli 0/1/2, safety |
| Schede & preset stampanti | `printers/*.json`, `printers/*.md` | Snapmaker U1, Klipper generica, FDM generica, Bambu, Prusa, Ender-3 V3, Voron |
| Profilo utente locale | `.u1/profile.json` *(gitignored)* | Configurazione attiva della stampante dell'utente |
| Procedure | `skills/<nome>/SKILL.md` | 9 skill universali (`configuring-printer`, `u1-pipeline`, …) |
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

Quando aggiorni: aggiungi una riga, non riscrivere la storia.
