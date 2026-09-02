---
name: u1-pipeline
description: Use when the user wants a 3D-printable part, OpenSCAD/CadQuery model, STL/3MF, multi-color U1 job, or anything that should end on a Snapmaker U1. Slash: /u1-pipeline
---

# U1 pipeline

L’utente è un principiante. Lingua semplice, **una domanda per volta**. Numeri U1 in `agent.md`. Intervista in `agent.md` §11.

```
Richiesta (anche vaga)
  → discovery: a cosa serve? foto/URL? mm? colori (max 4)? materiale?
  → ripeti in 3 bullet, attendi conferma
  → codice parametrico (.scad default)
        │
        ▼
  compiling-cad     stderr? ── inner loop (max 3) ──┐
        │ ok                                        │
        ▼                                           │
  inspecting-geometry  forma sbagliata? ────────────┤
        │  mostra le PNG e chiedi “è giusto?”       │
        ▼                                           │
  validating-dfam      mesh/pareti/bbox fail? ──────┘ outer loop (max 3)
        │ ok
        ▼
  u1 handoff  →  part.3mf + APRI_IN_ORCA.md
        │
        ▼
  guida a importare il 3MF in Snapmaker Orca
  slicing-orca / controlling-u1 SOLO se l’utente li chiede
```

## Discovery (non saltarla)

Se manca anche solo una di queste, chiedila **prima** del CAD:

| Cosa | Se l’utente non sa |
| --- | --- |
| Funzione del pezzo | “A cosa deve servire, in una frase?” |
| Riferimento visivo | “Hai una foto, uno screenshot o un link?” |
| Misure (mm) | Proponi un default e chiedi conferma |
| Colori | Default 1 colore su T0 (Toolhead 1) |
| Materiale | Default PLA |

Non usare le parole toolchanger, Moonraker, G-code, manifold. Di’ “file da aprire in Snapmaker Orca”.

## Durante i loop

- Inner: ogni fallimento di `u1 compile` torna all’LLM come `stderr`. Non chiedere all’utente di sistemare la sintassi.
- Outer: PNG + JSON DfAM. Se la forma è sbagliata, modifica il **sorgente**.
- Stesso fallimento dopo 3 tentativi → `HUMAN_REVIEW: …` e stop.
- Vietato: G-code a mano, STL come lista di vertici, T1 = Toolhead 1.

## Comandi

```bash
python scripts/u1 doctor
python scripts/u1 compile models/<nome>/part.scad -o models/<nome>/part.stl
python scripts/u1 preview models/<nome>/part.stl -d models/<nome>/preview
python scripts/u1 dfam models/<nome>/part.stl
python scripts/u1 handoff models/<nome>/part.stl -d models/<nome> --tool T0 --material PLA
# opzionale, stesso PC: python scripts/u1 open models/<nome>/part.3mf
```

## Output minimo

```
models/<nome>/part.scad
models/<nome>/part.stl
models/<nome>/preview/*.png
models/<nome>/part.3mf
models/<nome>/APRI_IN_ORCA.md
models/<nome>/README.md
```

Dopo il 3MF, elenca il percorso del file e i 6 passi di `APRI_IN_ORCA.md`. Non dire “ho finito” senza dire **quale file aprire**.
