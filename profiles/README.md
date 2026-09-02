Profili Snapmaker Orca **flattened** per il CLI (Metodo B).

I JSON stock con `"inherits": "…"` in headless cadono sui default: layer height e `filament_type` sbagliati. Prima di `u1 slice`, metti qui machine + process + filament già risolti.

Fonti:

- [Snapmaker/Orca_Presets](https://github.com/Snapmaker/Orca_Presets)
- Profilo macchina `Snapmaker U1 (0.4 nozzle)`
- Processo default `0.20 Standard @Snapmaker U1 (0.4 nozzle)`

Override: `U1_ORCA_MACHINE`, `U1_ORCA_PROCESS`, `U1_ORCA_FILAMENT` in `.env`.
