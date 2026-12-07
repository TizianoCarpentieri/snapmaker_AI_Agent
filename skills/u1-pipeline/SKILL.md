---
name: u1-pipeline
description: Use when the user wants a 3D-printable part, OpenSCAD/CadQuery model, STL/3MF, multi-color job, or anything that should end on their configured 3D printer (Snapmaker U1, Klipper/Moonraker, or Slicer-First FDM). Slash: /u1-pipeline
---

# Universal 3D Printing Pipeline

L’utente potrebbe essere un principiante. Lingua semplice, **una domanda per volta**. Regole universali in `agent.md`, specifiche macchina nella scheda `profile.docs` (es. `printers/snapmaker_u1.md`).

```text
Richiesta (anche vaga)
  → Passo 0: se manca `.u1/profile.json`, segui `skills/configuring-printer/SKILL.md` (`u1 discover` → `u1 init`)
  → Passo 1 (discovery pezzo): a cosa serve? foto/URL? mm? colori? materiale?
  → ripeti in 3 bullet, attendi conferma
  → codice parametrico (.scad default)
        │
        ▼
  compiling-cad        stderr? ── inner loop (max 3) ──┐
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
        ├─ Livello 1 (opt-in):  `u1 slice` (stima tempo/g + check G-code) → `u1 printer upload` (print=false)
        └─ Livello 2 (opt-in):  `u1 printer preflight` → conferma piatto libero (`AVVIA STAMPA` / `START PRINT`) → `u1 printer start`
```

## Passo 0 — Controllo ambiente e profilo

```bash
python scripts/u1 doctor
```

Se `profile.configured` è `false`, esegui `configuring-printer` prima di progettare.

## Discovery del pezzo (non saltarla)

Se manca anche solo una di queste info, chiedila **prima** del CAD:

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

## Consegna in base al livello di autonomia

- **Livello 0:** indica chiaramente il percorso di `part.3mf` e i passi della card `APRI_IN_*.md`. Puoi aggiungere in chiusura una sola riga: *"Se in futuro vuoi anche stime di tempo/materiale o invio Wi-Fi diretto, possiamo attivare il Livello 1 o 2."*
- **Livello 1 / 2:** segui `skills/slicing-orca/SKILL.md` e `skills/controlling-u1/SKILL.md`.
