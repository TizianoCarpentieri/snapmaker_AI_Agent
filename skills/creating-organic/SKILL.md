---
name: creating-organic
description: Partire da un'idea per una scultura o un complemento d'arredo, approvare il concept 2D e convertirlo in una geometria stampabile.
---

# Dall'idea al concept approvato

1. Segui [u1-pipeline](../u1-pipeline/SKILL.md). Chiarisci il gesto o l'emozione che conta, il punto di osservazione, il materiale e la scala, una domanda alla volta. Se ci sono sedi o incastri, tieni quelle quote come parti CAD separate.
2. Usa `u1 route organic` e `u1 concept "descrizione"`. Il CLI prepara un prompt proporzionato all'ugello. Con lo strumento immagini disponibile genera un concept per volta. Se manca, consegna il prompt e attendi un'immagine. Non improvvisare una scultura con primitive CAD.
3. Mostra il soggetto intero, monocromatico, con luce radente morbida. Valuta il profilo anche in piccolo, i vuoti fra gli elementi, l'espressione, l'equilibrio sulla base, i rilievi reali. Sposta giunzioni e supporti lontano dal volto. Se la forma è banale, proponi una variante in cui cambia il gesto o la composizione. Evita dettagli sostenuti solo dal colore.
4. Salva il file scelto in `models/<nome>/concept.png`. Esegui la simulazione qui sotto e mostra la stessa immagine all'utente. **Attendi un sì esplicito sul concept**. L'impronta identifica la versione approvata. Se il file cambia ripeti la revisione.

```bash
python scripts/u1 photo models/busto/concept.png --concept --height-mm 140 -d models/busto --dry-run
# Solo dopo l'approvazione, sostituisci HASH con approval_sha256
python scripts/u1 photo models/busto/concept.png --concept --approved-sha256 HASH --height-mm 140 -d models/busto
```

Segui [image-to-3d](../image-to-3d/SKILL.md) (locale GPU) oppure [rodin-mcp](../rodin-mcp/SKILL.md) (Hyper3D Rodin MCP, consigliato per volti/personaggi/sculture 360° o PC senza GPU dedicata, sempre previa verifica setup/auth e consenso sul piano dettagliato). Dopo la generazione esegui sempre i controlli delle 7 PNG e `u1 dfam`, confronta il risultato da tutti i lati e chiudi con le 3 varianti di stampa calibrate sullo slicer scelto dall'utente ([slicing-orca](../slicing-orca/SKILL.md)). Non chiudere la consegna se manca un dettaglio essenziale, anche con DfAM verde. Chiedi l'approvazione del 3D separatamente.
