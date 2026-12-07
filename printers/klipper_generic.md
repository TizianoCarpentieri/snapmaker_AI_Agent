# Scheda Stampante — Klipper / Moonraker Generica

Profilo universale per stampanti basate su **Klipper + Moonraker** (Voron, Creality K1/K2/Ender-3 V3, Elegoo Neptune 4, QIDI, Sovol, RatRig, ecc.).

## Come funziona il backend `moonraker-generic`

- **Discovery dinamico degli oggetti Klipper:** interroga prima `GET /printer/objects/list` per scoprire quali estrusori (`extruder`, `extruder1`, …), sensori filamento (`filament_switch_sensor *`, `filament_motion_sensor *`) e sensori temperatura esistono realmente su quella macchina.
- Nessun oggetto proprietario Snapmaker (`print_task_config`, `filament_detect`) viene richiesto su stampanti generiche.
- Porta Moonraker standard: **7125** (modificabile in `.u1/profile.json` o `PRINTER_PORT`).
- Camera: se non è impostato `camera_snapshot_url`, prova a scoprire automaticamente gli endpoint webcam tramite `GET /server/webcams/list`.

## Slicer consigliati

- **OrcaSlicer** (preferito per CLI headless + profili JSON flattenable).
- **PrusaSlicer** / **SuperSlicer** (modalità Slicer-First: `.3mf` pronto con colori e assegnazioni estrusore).

## Sicurezza e limiti

- I limiti reali di volume (`bed_mm`), ugello (`nozzle_mm`), numero estrusori (`extruders`) e temperature massime (`max_nozzle_temp`, `max_bed_temp`) vengono letti da `.u1/profile.json`.
- Upload sempre con `print=false`. Avvio stampa solo in Livello 2 dopo `preflight` verde e conferma esplicita (`AVVIA STAMPA` / `START PRINT`).
