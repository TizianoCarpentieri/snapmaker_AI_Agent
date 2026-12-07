---
name: configuring-printer
description: Use on first run (when .u1/profile.json is missing) or when the user wants to configure/change their 3D printer, slicer, nozzle size, network IP, or autonomy level (0/1/2). Slash: /configuring-printer
---

# Configuring Printer (Discovery & Vestizione)

Obiettivo: adattare la toolchain alla stampante dell'utente in meno di 60 secondi, senza gergo tecnico.

## Passo 1 — Ispezione automatica (read-only)

```bash
python scripts/u1 discover
```

Il JSON dice:
- `profile.configured`: se `false`, il profilo utente `.u1/profile.json` non esiste ancora.
- `slicers`: quali slicer sono già presenti sul PC (Snapmaker Orca, OrcaSlicer, Bambu Studio, PrusaSlicer, Cura).
- `presets`: preset pronti in `printers/`.

## Passo 2 — Proponi 2 modalità all'utente

Parla semplice. Proponi:

1. **Modalità Rapida (1 risposta):**
   - *"Scegli una di queste opzioni e partiamo subito: **Snapmaker U1**, **Stampante Klipper/Moonraker** (Voron, Creality K1/Ender-3 V3, Neptune 4, QIDI, Sovol), oppure **Altra stampante FDM** (Bambu, Prusa, Marlin, ecc.)."*
2. **Modalità Guidata (3–4 domande brevi, una per volta):**
   - **Stampante e volume:** *"Che stampante hai? (Se conosci le misure del piatto in mm dimmele, altrimenti le propongo io e mi confermi.)"*
   - **Slicer:** usa automaticamente quello rilevato da `u1 discover` (chiedendo conferma) o consiglia quello giusto per la sua macchina.
   - **Livello di automazione:**
     - **Livello 0 (consigliato per iniziare):** ti consegno il file `.3mf` pronto da aprire nello slicer.
     - **Livello 1:** preparo anche stime di tempo/materiale e invio il file alla stampante via Wi-Fi (senza farla partire).
     - **Livello 2:** come Livello 1, ma posso anche avviare la stampa dopo controlli di sicurezza e la tua conferma esplicita (`AVVIA STAMPA`).

## Passo 3 — Salva il profilo

Esempi di `u1 init`:

```bash
# Snapmaker U1 (Livello 0 rapido)
python scripts/u1 init --preset snapmaker-u1 --autonomy 0

# Klipper / Moonraker generica (es. Voron / K1 / Neptune 4) in Livello 1 con auto-flatten profili
python scripts/u1 init --preset klipper-generic --name "Elegoo Neptune 4 Pro" \
  --bed 225,225,265 --extruders 1 --nozzle 0.4 \
  --slicer orcaslicer --backend moonraker-generic --host 192.168.1.50 --autonomy 1 --auto-flatten

# Qualsiasi FDM in modalità Slicer-First (Livello 0)
python scripts/u1 init --preset fdm-generic --name "Mia Stampante" --bed 220,220,220 --slicer prusaslicer
```

## Modifiche successive

Per cambiare un singolo parametro (ugello, IP, livello autonomia 0/1/2) senza rifare tutto:

```bash
python scripts/u1 profile show
python scripts/u1 profile set --autonomy 2
python scripts/u1 profile set --nozzle 0.6
```

Dopo `init`, carica la scheda indicata in `profile.docs` (es. `printers/snapmaker_u1.md`) e lancia `python scripts/u1 doctor`.
