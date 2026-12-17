---
name: checking-environment
description: Use when cloning this repo, before the first CAD compile, when OpenSCAD/slicer/Python fail to start, or when the user asks to bootstrap/doctor/replicate the environment. Slash: /checking-environment
---

# Checking Environment

Un LLM non deve indovinare i binari. Lo stato dell’ambiente è un JSON deterministico.

## Obbligo

Prima di `compile` / `preview` / `dfam` in una sessione nuova (o dopo un errore “command not found”):

```bash
python scripts/u1 doctor
```

- `ok` indica il core. Controlla `tiers` e `u1 route cad|organic|photo|mesh` per la singola attività. `ready` indica le dipendenze disponibili, non la riuscita di una generazione.
- `profile.configured: false` → esegui `skills/configuring-printer/SKILL.md` (`u1 discover` → `u1 init`).
- `errors` non vuoto → **non** generare geometria. Mostra gli errori e indica il bootstrap corretto per l'OS.
- `warnings` (slicer assente, profili non ancora flattened, host stampante vuoto) → il loop CAD resta pienamente operativo.
- Nota: `tiers.slicing` è `true` **solo** se esiste uno slicer CLI **e** i profili flattened sono pronti (`u1 profiles sync`).

## Controlli per percorso

| Verifica | Come interpretarla |
| --- | --- |
| `openscad.ok` / `build123d` | Necessario il primo per SCAD, il secondo per Python CAD. `ok_for_build123d` controlla solo la versione Python. |
| `mesh_edit` / `mesh_voxel` | Operazioni CPU di base e remesh opzionale con `u1 setup-pack mesh-edit`. `blender` è solo informativo. |
| `nvidia.devices` / `cuda_toolkit` | GPU, VRAM in MiB e driver da nvidia-smi. nvcc è un controllo separato. |
| `ai3d_local` / `ai3d_local_multiview` | CLI eseguibile, pesi presenti, GPU, più il flag `--view` per 3–4 immagini. Per le dipendenze mancanti usa `u1 setup-pack ai3d-local --dry-run` con eventuale `--multiview`. |
| `ai3d_cloud` | Pacchetti isolati e chiave presente. Nessuna verifica remota, di credito o di costo. Chiedi consenso prima di inviare foto. |

Senza NVIDIA continua con CAD o mesh. Non installare CUDA nel core. Non presumere cosa sia installato su un altro computer. Esegui lì `doctor` e `discover`. Vedi [procedura RTX 3090](../../docs/REQUIREMENTS.md).

## Replica da clone (nessun Python di sistema richiesto)

I wrapper installano `uv` e lanciano `bootstrap.py` direttamente con Python 3.12 gestito da `uv`:

```powershell
# Windows (PowerShell)
powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1
.\.venv\Scripts\activate
```

```bash
# macOS / Linux
bash scripts/bootstrap.sh
source .venv/bin/activate
```

Il bootstrap è leggero di default: crea `.venv` (Python 3.12), installa OpenSCAD e **rileva** gli slicer già presenti sul PC senza scaricare 200 MB inutili. Per scaricare anche uno slicer: `--install-slicer snapmaker-orca` oppure `--install-slicer orcaslicer`.

**Se l’utente non sa cos’è Python in VS Code:** `.vscode/settings.json` punta già al `.venv` in modo cross-platform. Se VS Code agganciasse comunque un altro Python, guida con `docs/SCEGLI_PYTHON.md` (seleziona `.venv` con `3.12`).
