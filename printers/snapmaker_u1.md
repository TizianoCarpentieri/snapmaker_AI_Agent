# Scheda Stampante — Snapmaker U1

Specifiche vincolanti e failure mode noti per la **Snapmaker U1** (FDM CoreXY con SnapSwap a 4 toolhead indipendenti).

## Fonti di verità (priorità)

1. Wiki ufficiale U1: https://wiki.snapmaker.com/en/snapmaker_u1 (FAQ: https://wiki.snapmaker.com/en/FAQ/u1)
2. `Manual_Asset/Snapmaker_U1_Quick_Start_Guide_V1.2.0.md`
3. Snapmaker Orca QSG: https://wiki.snapmaker.com/en/snapmaker_orca/qsg — Download: https://www.snapmaker.com/snapmaker-orca
4. Firmware open source: https://github.com/Snapmaker/u1-klipper · https://github.com/Snapmaker/u1-moonraker · https://github.com/Snapmaker/u1-fluidd
5. Supporto / firmware: https://support.snapmaker.com

**Snapmaker Luban non è compatibile con la U1.** Non proporlo.

## Specifiche hardware

| Parametro | Valore | Nota |
| --- | --- | --- |
| Volume nominale / safe | **270 × 270 × 270 mm** / **250³ mm** | Lasciare margine per prime tower e brim |
| Area Orca effettiva | ~0.5–270.5 × 1–271 mm, Z 270.05 | Profilo `Snapmaker U1 (0.4 nozzle)` |
| Toolhead | **4** indipendenti (SnapSwap, ~5 s, offset ≤ 0.04 mm) | Max **4 filamenti per plate** |
| Ugello di serie | 0.4 mm acciaio inox (0.2 / 0.6 / 0.8 hardened) | Deve coincidere tra slicer e touchscreen (`Settings > Maintenance > Toolhead Info`) |
| Flusso max hotend | 32 mm³/s | ABS 280 °C |
| T max ugello / letto | **300 °C** / **100 °C** | Superare 300 °C → errore `0003-0523-0000-0036`; carbon-fiber plate < 80 °C |
| Layer height (0.4 mm) | 0.08–0.32 mm (default **0.20 mm**) | Profilo `0.20 Standard @Snapmaker U1 (0.4 nozzle)` |
| Materiali base (open) | PLA, PETG, TPU, PVA (PCTG) | Con top cover: ABS, ASA, PA, PC (+ hardened per CF/GF) |
| Rete | Wi-Fi **solo 2.4 GHz**, USB | Fluidd `:80`, Moonraker `:7125`, LAN Mode MQTT `1884` |

## Nomenclatura toolhead (critico)

Mai assumere `T1 = Toolhead 1`. Usare sempre entrambe le etichette:

| Touchscreen | G-code / Orca | Oggetto Klipper | Canale |
| --- | --- | --- | --- |
| Toolhead 1 | **T0** | `extruder` | 0 |
| Toolhead 2 | **T1** | `extruder1` | 1 |
| Toolhead 3 | **T2** | `extruder2` | 2 |
| Toolhead 4 | **T3** | `extruder3` | 3 |

- Installazione fisica: Toolhead 1 latch **a sinistra**, Toolhead 2/3/4 latch **a destra**; marker rosso non visibile; mai muovere lo swapper a mano.
- Stato Moonraker: leggere sempre `toolhead.extruder` + tutti e quattro (`extruder`..`extruder3`) + `print_task_config` + `filament_detect`.

## Criticità note (wiki + campo)

| Criticità | Sintomo / Codice | Regola |
| --- | --- | --- |
| G-code non-Orca o T > 300 °C | `0003-0523-0000-0006` / `0036` | Solo Snapmaker Orca (o OrcaSlicer profilo U1); macro `PRINT_START` obbligatoria |
| > 4 filamenti / mapping errato | `G1 X-nan Y-nan` (`0003-0529-0000-0014`) | Clamp a 4 filamenti; `u1 check-gcode` blocca i `NaN` |
| Prime tower fuori piatto | `XY movement exceeded travel limit` | Usare safe bed 250³ mm o verificare tower in Orca |
| 3MF di altri ecosistemi o OrcaSlicer upstream (`2.3.x`) | Preset/tempi/grammi diversi, `nozzle_type: hardened_steel`, popup *Trasferisci* parziale | Per scambiare `.3mf` tra PC con cifre identiche salvare/esportare nativamente in **Snapmaker Orca `2.4.2`** (`Snapmaker U1 (0.4 nozzle)`, `stainless_steel`, `0.16mm/0.20mm Standard @Snapmaker U1`, 4 slot `Generic PLA @U1 0.4 nozzle`, senza chiave `compatible_prints`); *"Trasferisci"* copia solo `different_settings_to_system` (non `layer_height`/`wall_loops`/accelerazioni se assenti). Per 3MF esterni usare [U1 Converter](https://u1convert.com/#); togliere `.zip` se aggiunto da chat/browser |
| Avviso `1000C001` in PLA (`bed_temperature_too_high_than_filament`) | Warning informativo su PEI `65 °C > 45 °C` vitrificazione | Comportamento normale del profilo `Generic PLA @U1 0.4 nozzle` in Snapmaker Orca 2.4.2; per stampe lunghe in PLA (6–10 h) tenere **porta e/o top cover aperti** contro *heat creep* |
| Densità filamento = 0 | `Unrecognized Gcode type` | Verificare `filament_density > 0` (PLA tipico 1.24 g/cm³) |
| Ugello slicer ≠ stampante | Job rifiutato / warning calibrazione | Allineare diametro e tipo (`stainless_steel` di serie su 0.4 mm, `hardened_steel` solo con hotend indurito) tra touchscreen e profilo slicer; in caso di cache stantia su touchscreen tenere premuto il file per *rescan* metadati |
| Profili CLI con `inherits` o BOM UTF-8 | Fallback silenzioso a PLA / `0.20` o profilo stampante errato (`@M1`) | Usare sempre `u1 profiles sync` (`profiles_flatten.py` legge `utf-8-sig` per i JSON ufficiali 2.4.2 con BOM) |
| G-code 2.4.2 con `M83` + `G90` + `E.xxxx` / `G2-G3` | Parser naive perdono estrusioni sopra `Z = 1,5 mm` | `u1 check-gcode` gestisce `E.xxxx`, archi `G2/G3` e mantiene `M83` invariato dopo `G90` |
| Viewport 3D bianco su Snapmaker Orca 2.4.2 (Windows 11) | `wxGLCanvas` bianco dopo doppia istanza / cache corrotta | Chiudere tutte le istanze, ripulire `%APPDATA%\Snapmaker_Orca` e `%LOCALAPPDATA%\Snapmaker_Orca\EBWebView`, riavviare una singola istanza |
| Camera `monitor.jpg` stantia | Falso "piatto libero" | Verificare timestamp fresco prima di Livello 2 |
| Lingua DE/FR su Orca ≤ 2.1.1 | Decimali con virgola / bug LAN | Usare Snapmaker Orca ≥ 2.1.2 (consigliato **`2.4.2`**, stessa build tra PC che condividono `.3mf`) |
