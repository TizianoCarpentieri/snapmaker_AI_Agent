# Apri questo file in Snapmaker Orca

Questo è il modello pronto da stampare su **Snapmaker U1** (ugello **0.4 mm**). Non serve scrivere G-code: lo crea Snapmaker Orca.

## File da aprire

- `C:\Users\t.carpentieri.1971\Desktop\PC27112026\RICERCA\Altro\snapmaker_AI_Agent\models\donna_nera_oro\rodin_orig_mcp\part.3mf`

(Piano B se lo slicer non importa il 3MF — file STL singoli:)
- `C:\Users\t.carpentieri.1971\Desktop\PC27112026\RICERCA\Altro\snapmaker_AI_Agent\models\donna_nera_oro\rodin_orig_mcp\part.stl`

## Parti e materiali

| Parte | Slot / Testina | Materiale | Colore |
| --- | --- | --- | --- |
| `part_ready` | **T0** (Toolhead 1) | **PLA** | `#CCCCCC` |

## Cosa fare, in ordine

1. Sul computer collegato alla stampante, apri **Snapmaker Orca**.
2. Menu **File → Import** (oppure trascina `part.3mf` nella finestra).
3. Controlla in alto a sinistra la stampante: **Snapmaker U1** (ugello **0.4 mm**).
4. Verifica i colori/estrusori nella tabella qui sopra (il 3MF include già l'assegnazione automatica).
5. Controlla che la faccia piatta del pezzo appoggi sul piatto. Clicca **Slice Plate**.
6. Invia alla stampante via rete oppure esporta il file su USB / scheda SD.

## Da ricordare

- Non aprire questo file in Snapmaker Luban, Cura, PrusaSlicer o Bambu Studio.
- Non inventare temperature a mano: usa i preset Snapmaker U1 (max ugello 300 °C, letto 100 °C).
- Massimo 4 filamenti per piatto. Questo job usa 1 slot.

Mappa estrusori: T0 = Toolhead 1, T1 = Toolhead 2, T2 = Toolhead 3, T3 = Toolhead 4.
