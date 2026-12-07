# Scheda Stampante — FDM Generica (Slicer-First)

Profilo universale per **qualsiasi stampante FDM** (Bambu Lab, Prusa, Creality Marlin, Anycubic, FlashForge, Snapmaker Artisan/J1/A-series, ecc.) in modalità **Slicer-First** (Livello 0).

## Come funziona

- Nessuna dipendenza di rete o API stampante (`backend.type = "none"`, zero avvisi di rete in `u1 doctor`).
- Tutti i controlli DfAM (`bed_mm`, `safe_bed_mm`, `nozzle_mm`, spessore minimo parete `2 × nozzle_mm`, sbalzi) si adattano automaticamente ai parametri configurati in `.u1/profile.json`.
- L'output è un `.3mf` standard conforme 3MF Core (colori `#RRGGBB` + `Metadata/model_settings.config` compatibile con **OrcaSlicer, Bambu Studio, PrusaSlicer, Snapmaker Orca**) + `.stl` di backup + istruzioni passo-passo personalizzate per lo slicer configurato.
- Se lo slicer è **OrcaSlicer** o **Bambu Studio**, è comunque possibile usare lo slicing locale CLI (`u1 slice`) per ottenere stime di tempo e grammi di filamento prima di esportare su scheda SD / app della stampante.
