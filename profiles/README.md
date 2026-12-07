# Profili Slicer Flattened (`profiles/local/`)

I JSON stock di **Snapmaker Orca**, **OrcaSlicer** e **Bambu Studio** usano la chiave `"inherits": "..."`. In modalità CLI headless, profili non appiattiti causano fallback silenziosi a layer height e filamenti sbagliati.

Per questo `u1 slice` **rifiuta via codice** qualsiasi profilo che contiene ancora `"inherits"`.

## Generazione automatica (consigliata)

Legge automaticamente i profili dallo slicer installato sul PC, risolve ricorsivamente l'intera catena `"inherits"` (con rilevamento cicli e controllo `filament_density > 0`) e salva i JSON pronti in `profiles/local/<printer-id>/`:

```bash
python scripts/u1 profiles sync
```

## Uso manuale / ispezione

```bash
# Elenca i profili trovati localmente
python scripts/u1 profiles list --filter "Snapmaker U1"

# Appiattisce un singolo JSON
python scripts/u1 profiles flatten /path/to/profile.json -o profiles/local/custom.json

# Oppure da una directory specifica (es. clone di Snapmaker/Orca_Presets)
python scripts/u1 profiles sync --source-dir /path/to/Orca_Presets --machine "Snapmaker U1" --process "0.20 Standard" --filament "PLA"
```

La cartella `profiles/local/` è in `.gitignore`. I percorsi vengono salvati automaticamente in `.u1/profile.json` e `.env`.
