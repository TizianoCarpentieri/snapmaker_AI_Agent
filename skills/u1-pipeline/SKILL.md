---
name: u1-pipeline
description: Use when the user wants a 3D-printable part, OpenSCAD/CadQuery model, STL/3MF, multi-color job, or anything that should end on their configured 3D printer (Snapmaker U1, Klipper/Moonraker, or Slicer-First FDM). Slash: /u1-pipeline
---

# Universal 3D Printing Pipeline

L’utente potrebbe essere un principiante. Lingua semplice, **una domanda per volta**. Contratto unico in `AGENTS.md`, regole universali in `docs/KNOWLEDGE.md`, specifiche macchina nella scheda `profile.docs` (es. `printers/snapmaker_u1.md`).

```text
Richiesta (anche vaga)
  → Passo 0: se manca `.u1/profile.json`, segui `skills/configuring-printer/SKILL.md` (`u1 discover` → `u1 init`)
  → Passo 1 (discovery pezzo): a cosa serve? foto/URL? mm? colori? materiale?
  → ripeti in 3 bullet, attendi conferma
  → u1 route (vedi tabella) e skill del caso
        │
        ▼
  CAD / mesh / foto    errori? ── correzione (max 3) ─┐
        │ ok                                           │
        ▼                                              │
  inspecting-geometry  forma sbagliata? ───────────────┤
        │  mostra le PNG e chiedi “ti sembra giusto?” │
        ▼                                              │
  validating-dfam      mesh/pareti/bbox fail? ─────────┘ outer loop (max 3)
        │ ok
        ▼
  u1 handoff  →  part.3mf (colori + estrusori reali) + card APRI_IN_*.md
        │
        ├─ Livello 0 (default): consegna part.3mf + guida (o `u1 open part.3mf`)
        ├─ Livello 1 (opt-in):  `u1 slice` → `u1 check-gcode` → `u1 printer upload` (print=false)
        └─ Livello 2 (opt-in):  `u1 printer preflight` → conferma piatto libero (`AVVIA STAMPA` / `START PRINT`) → `u1 printer start`
```

## Passo 0 — Controllo ambiente, capacità PC e gate pre-download

```bash
python scripts/u1 doctor
```

Leggi `capabilities` in `u1 doctor` per verificare subito cosa supporta questo PC: **AI 3D locale** (GPU/VRAM), **CAD** (`OpenSCAD` / `build123d`) per creare o modificare geometrie, **pipeline di verifica/correzione immagini e mesh** (`preview`, `dfam`, `mesh`, `eval`, `mv-check`), **Hyper3D Rodin MCP / CLI** e **slicer installati**.
Se `profile.configured` è `false`, esegui `configuring-printer` prima di progettare.
Dopo il colloquio, esegui `python scripts/u1 route CASO` (aggiungendo `--views 3|4`, `--engine rodin-mcp|pixal3d-mv|direct3d|fal-meshy` e `--need-slice` se servono stime di tempo/grammi o Livello 1/2).
- Se il PC non ha GPU locale adeguata — o se l'utente chiede una scultura/personaggio organico complesso — proponi onestamente [rodin-mcp](../rodin-mcp/SKILL.md) (guidando setup/login OAuth se manca e chiedendo sempre il consenso sul piano dettagliato prima di generare).
- Se `ready` è `true` e non ci sono `missing_actions` bloccanti → presenta il piano di azione all'utente e, dopo consenso, procedi.
- Se `missing_actions` non è vuoto → esegui eventuali `dry_run_command`, spiega chiaramente all'utente cosa manca e quanto pesa il download (`approx_download`), **attendi conferma esplicita**, installa solo lo stretto necessario e riparti. Non scaricare mai app, slicer o modelli AI di nascosto.

## Instradamento dopo il colloquio

| Caso | Skill | CLI | Pack |
| --- | --- | --- | --- |
| Funzione, quote o accoppiamenti | [compiling-cad](../compiling-cad/SKILL.md) | `u1 route cad` → `u1 compile` | core + OpenSCAD o `cad` |
| Modifica STL, OBJ, 3MF | [editing-mesh](../editing-mesh/SKILL.md) | `u1 route mesh` → `u1 mesh` | core, `mesh-edit` per voxel |
| Oggetto organico da 1 o 3–4 foto (locale o fal) | [image-to-3d](../image-to-3d/SKILL.md) | `u1 route photo --views N` → `u1 photo` | `ai3d-local` o `ai3d-cloud` con consenso |
| Scultura / personaggio ad alta qualità via Hyper3D Rodin MCP | [rodin-mcp](../rodin-mcp/SKILL.md) | `u1 route photo|organic --engine rodin-mcp` | MCP `https://api.hyper3d.com/api/mcp` (OAuth) o `@hyper3d/cli` |
| Scultura o arredo da un'idea | [creating-organic](../creating-organic/SKILL.md) | `u1 route organic` → `u1 concept` → approvazione immagine → `u1 photo --concept` o Rodin MCP | strumento immagini + pack foto o Rodin MCP |

Controlla `ready` e `missing_actions`. Se manca qualcosa, esegui prima eventuali `dry_run_command` e chiedi consenso esplicito all'utente prima di lanciare il comando in `missing_actions` (dopo aver verificato i [requisiti](../../docs/REQUIREMENTS.md)). Il percorso foto include le anteprime e il controllo DfAM. Non ripetere una generazione a pagamento durante i tentativi di correzione. Per le misure di precisione mantieni il CAD anche se l'utente fornisce una foto di riferimento.

## Discovery del pezzo (non saltarla)

Completa queste informazioni prima di progettare.

| Cosa | Se l’utente non sa |
| --- | --- |
| Funzione del pezzo | “A cosa deve servire, in una frase?” |
| Riferimento visivo | “Hai una foto, uno screenshot o un link?” |
| Misure (mm) | Proponi un default concreto e chiedi conferma |
| Colori / materiali | Default 1 colore su `T0` (se `profile.extruders > 1`, indica il massimo) |
| Materiale | Default PLA |

## Durante i loop

- **Inner:** ogni fallimento di `u1 compile` torna all’LLM come `stderr`. Sistema tu il codice (max 3 tentativi).
- **Outer:** PNG + JSON `u1 dfam` (che usa automaticamente `bed_mm`, `safe_bed_mm`, `nozzle_mm` del profilo attivo). Se qualcosa non va, modifica il **sorgente**.
- Stesso fallimento dopo 3 tentativi → `HUMAN_REVIEW: …` e stop.
- **Vietato:** G-code a mano, STL come lista di vertici, `T1 = Toolhead 1`.

## Priorità alla qualità

Leggi `decorative_strategy` nel rapporto DfAM. Verifica prima silhouette, piani di luce, vuoti intenzionali, dettagli e appoggio. Mostra le viste e chiedi conferma dopo la verifica. Controlla cuciture, tetti, supporti e cambi di testina nello slicer. Per sculture non portanti confronta pareti e riempimenti leggeri mantenendo identica la qualità visibile. `u1 compare-slices` confronta tempo e grammi stimati solo fra varianti approvate. Nessuna modifica automatica ai preset.

## Comandi

```bash
python scripts/u1 doctor
python scripts/u1 compile models/<nome>/part.scad -o models/<nome>/part.stl
python scripts/u1 preview models/<nome>/part.stl -d models/<nome>/preview
python scripts/u1 dfam models/<nome>/part.stl
# Monocolore:
python scripts/u1 handoff models/<nome>/part.stl -d models/<nome> --tool T0 --material PLA
# Multicolore / multiparte:
python scripts/u1 handoff models/<nome>/toolmap.json -d models/<nome>
# Apertura nello slicer (Livello 0):
python scripts/u1 open models/<nome>/part.3mf
```

## Consegna `.3mf` e Ottimizzazione Slicer (3 Varianti)

Una volta ottenuta l'approvazione visiva del modello 3D e completato `u1 handoff`:
1. Conferma **quale slicer** vuole usare l'utente (Snapmaker Orca, OrcaSlicer, Bambu Studio, PrusaSlicer, Cura, …) e verifica la documentazione ufficiale di quello slicer (vedi [slicing-orca](../slicing-orca/SKILL.md)).
2. Proponi **3 versioni di stampa distinte** (Sicurezza & Dettaglio · Bilanciata · Rapida & Risparmio Materiale) con confronto trasparente su **tempi**, **sicurezza/riuscita** e **grammi di filamento** (calcolati realmente via `u1 slice --set ...` + `u1 compare-slices` se CLI disponibile, oppure come tabella parametri esatti dello slicer scelto in Livello 0).
- **Livello 0:** indica chiaramente il percorso di `part.3mf`, le 3 configurazioni proposte per lo slicer scelto e i passi della card `APRI_IN_*.md`. Puoi aggiungere in chiusura una sola riga: *"Se in futuro vuoi anche stime automatiche di tempo/materiale o invio Wi-Fi diretto, possiamo attivare il Livello 1 o 2."*
- **Livello 1 / 2:** segui `skills/slicing-orca/SKILL.md` e `skills/controlling-u1/SKILL.md`.
