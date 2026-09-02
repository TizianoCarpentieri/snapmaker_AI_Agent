---
name: controlling-u1
description: Use when talking to the Snapmaker U1 over LAN/Moonraker — status, temperatures, upload, start/cancel print. Never for unrestricted motion or silent print=true. Slash: /controlling-u1
---

# Controlling U1 (Moonraker, gated)

Serve `SNAPMAKER_U1_HOST` in `.env`. Porta default **7125**. Fail-closed: se non sei sicuro, non muovere la macchina.

```bash
python scripts/u1 printer status
python scripts/u1 printer upload models/<nome>/slice/job.gcode
```

Upload è sempre `print=false`. Lo start è un comando **separato**:

```bash
python scripts/u1 printer start <filename> --confirm "START PRINT"
```

`--confirm` deve essere esattamente `START PRINT`. Un “ok” non basta. Lo script rifiuta `print=true` sull’upload.

## Prima di start (checklist, `agent.md` §8)

1. Header G-code U1-safe.
2. `print_task_config` allineato a T0–T3 (T0 = Toolhead 1 = `extruder`).
3. Letto libero: conferma operatore (foto camera solo se fresca).
4. Frase di start esplicita.

Status: leggi `toolhead.extruder`, non solo `extruder` (può essere PARKED mentre stampa T1).

Vietato senza conferma: moto, heat, toolchange, resume, cancel, emergency. Cancel di una stampa in corso è comunque un atto fisico — chiedi.
