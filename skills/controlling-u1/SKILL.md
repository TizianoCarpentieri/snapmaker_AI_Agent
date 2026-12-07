---
name: controlling-u1
description: Use when talking to a network 3D printer (Snapmaker U1 or generic Klipper/Moonraker) — status, camera snapshot, validated upload (Level 1), deterministic preflight and safety-gated print start (Level 2). Slash: /controlling-u1
---

# Controlling Printer (Moonraker U1 & Generic Klipper — Safety-Gated)

Supporta tre backend selezionati dal profilo attivo (`.u1/profile.json`):
- **`none`:** modalità Slicer-First (nessuna chiamata di rete).
- **`moonraker-u1`:** Snapmaker U1 completa (`T0`–`T3`, `extruder`..`extruder3`, `print_task_config`, `filament_detect`).
- **`moonraker-generic`:** qualsiasi stampante Klipper/Moonraker (Voron, Creality K1/Ender-3 V3, Neptune 4, QIDI, Sovol) con **discovery dinamico** via `/printer/objects/list`.

## Gate di Autonomia (applicati dal codice Python)

- **Livello 0:** solo lettura `status`; `upload` e `start` bloccati.
- **Livello 1 (semi-auto):** `status`, `files`, `snapshot`, `upload` (`print=false`), `preflight` diagnostico; `start` bloccato.
- **Livello 2 (stampa guidata):** tutto + `start` solo se `preflight` è verde **e** l'utente digita la frase esplicita.

Per cambiare livello (solo dopo consenso esplicito dell'utente):
```bash
python scripts/u1 profile set --autonomy 1   # oppure 2
```

## Comandi

```bash
# Stato live (legge toolhead.extruder e oggetti scoperti dinamicamente)
python scripts/u1 printer status

# Scatta snapshot camera fresco (controlla timestamp/freshness)
python scripts/u1 printer snapshot -o models/<nome>/bed_check.jpg

# Livello 1+: valida G-code e carica con print=false (accetta .gcode o .gcode.3mf)
python scripts/u1 printer upload models/<nome>/slice/part.gcode

# Livello 2: preflight deterministico prima di chiedere conferma all'utente
python scripts/u1 printer preflight part.gcode --local-file models/<nome>/slice/part.gcode
```

## Avvio Stampa Guidato (Livello 2 — Fail-Closed)

Prima di invocare `start`:
1. Esegui `u1 printer preflight` e verifica `can_start: true`.
2. Mostra all'utente il riepilogo (`summary_it`: tempo, grammi, materiale) e l'eventuale foto camera fresca (`snapshot_path`).
3. Chiedi esplicitamente: **"Confermi che il piatto è libero e il filamento è pronto? Scrivi `AVVIA STAMPA` (oppure `START PRINT`) per avviare."**
4. Solo dopo aver ricevuto la frase esatta dall'utente (un "ok" generico **non** basta), esegui:

```bash
python scripts/u1 printer start part.gcode \
  --local-file models/<nome>/slice/part.gcode \
  --confirm "AVVIA STAMPA"
```

`start` riesegue comunque tutti i controlli `preflight` nel codice prima di inviare `/printer/print/start`.

**Vietato senza conferma esplicita:** movimenti assi, riscaldamento, toolchange, pause/resume/cancel, emergency stop.
