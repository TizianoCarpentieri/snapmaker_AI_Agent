---
name: image-to-3d
description: Ricostruire una scultura da una foto o da tre o quattro viste coerenti, solo geometria, fino alla verifica per stampa FDM.
---

# Da foto a scultura

Leggi `AGENTS.md`, `docs/KNOWLEDGE.md`, il profilo e [la procedura comune](../u1-pipeline/SKILL.md). Chiedi l'altezza finale in mm e quali dettagli sono essenziali. Un'immagine non determina le quote né il retro. Per accoppiamenti meccanici usa il CAD.

1. Preferisci luce diffusa, soggetto intero, sfondo semplice, ottica e distanza costanti. Usa una foto oppure **fronte, destra, retro, eventuale sinistra**, a intervalli di 90° rispetto all'osservatore frontale. Mai collage o pose diverse. Una maschera PNG con trasparenza reale conserva il controllo sui contorni.
2. Verifica `u1 doctor` e `u1 route photo --views N` (aggiungi `--need-slice` se l'utente vuole anche stime di tempo/grammi dallo slicer). Se `missing_actions` non è vuoto, esegui prima `u1 setup-pack ai3d-local --dry-run` (con `--multiview` per 3–4 viste), informa l'utente su hardware, prerequisiti (driver NVIDIA ≥ 580 o toolchain C++/CUDA) e download (~11,1 GB per TRELLIS.2), e **attendi conferma esplicita** prima di lanciare `u1 setup-pack ai3d-local` (vedi [requisiti](../../docs/REQUIREMENTS.md)). Verifica `ai3d_local_multiview`. Se manca, conserva tutte le viste e informa l'utente.
3. Simula prima con `--dry-run`. Per un concept segui [creating-organic](../creating-organic/SKILL.md). Per ali, dita, corde o inserti usa `--keep-parts`, poi [editing-mesh](../editing-mesh/SKILL.md). Altrimenti resta il corpo maggiore per volume e il rapporto conta le rimozioni. Rivedi sempre ciò che è stato escluso.

```bash
python scripts/u1 photo front.jpg right.jpg back.jpg -d models/busto --height-mm 140 --keep-parts --dry-run
python scripts/u1 photo front.jpg right.jpg back.jpg -d models/busto --height-mm 140 --keep-parts
```

Il motore locale scontorna con BiRefNet se manca l'alpha (usa `--dump-bg` per salvare e verificare `ai3d/cutout.png`, specie su soggetti scuri o lucidi). Per il multi-view open-source usa **viste rigide a 90° esatti** (angoli deviati come ~75° impastano profili e lineamenti) e verifica sempre la documentazione ufficiale di modelli/checkpoint correnti prima di fissare engine o parametri. Usa 1024 e seed 42 come riferimento, 512 per prove, 1536 solo dopo verifica della memoria. Per ritratti o sculture figurative da singola vista frontale, preferisci `--engine pixal3d` (con `--fov` calibrato, es. `--fov 30` su scatti teleobiettivo) + `--solidify` (chiusura lossless dei gusci DC cavi) e opzionale `--target-faces 1200000` (decimazione QEM pulita via `post-replay`). Per raffinare dettagli su una mesh multi-vista è disponibile `--engine direct3d` (`--coarse-mesh`, `--d3d-cfg` moderato verificato sulla doc ufficiale — es. `3.5–4.0` anziché `5.0`, che increspa le superfici lisce/pelle — con più `--d3d-steps`, input de-righato da eventuali layer FDM e tetto sicuro `--d3d-max-tokens 56000`). Cambia una variabile per prova e usa cartelle distinte. Il seed aiuta a confrontare, non garantisce identità fra GPU.

**Alternative cloud opt-in (su richiesta e consenso):**
- **Hyper3D Rodin MCP (consigliato per volti, personaggi e sculture 360° o su PC senza GPU 16–24 GB):** segui [rodin-mcp](../rodin-mcp/SKILL.md) (`python scripts/u1 route photo --engine rodin-mcp`). Verifica prima se l'MCP è configurato e autenticato; se manca guida il setup; presenta sempre il piano dettagliato prima di consumare crediti.
- **fal.ai / Meshy (`--engine fal-meshy`):** spiega invio dei ritagli e costi, attendi consenso per quel lavoro, quindi usa `u1 setup-pack ai3d-cloud`, `FAL_KEY` privata e `--engine fal-meshy --allow-paid-cloud`. Lo scontorno ISNet è locale. Nessun fallback automatico. Se la richiesta si interrompe controlla prima lo storico del fornitore. Non ripetere una spesa alla cieca.

Il comando salva gli ingressi locali e `ai3d/job.json`, conserva `ai3d/raw.glb`, ripara, taglia 0,6 mm alla scala finale (`--cut-mm`), chiude la base a Z=0, scala, esegue `preview` e `dfam`. Se serve correggere il taglio riparti dal GLB con `mesh repair`. Non rigenerare a pagamento. Se fallisce la riparazione mostra il difetto, valuta un remesh esplicito o una nuova ricostruzione.

Con `--keep-parts` e più corpi, `bodies/toolmap.json` conserva le posizioni e assegna inizialmente T0 (Toolhead 1 sulla U1). DfAM verifica anche le parti minute. Se riassegni i materiali ripeti anteprima e verifica sulla mappa aggiornata. Controlla se i dettagli sospesi richiedono incastri o una stampa separata.

Confronta le sette PNG con il riferimento, anche retro, spazi negativi e base. Leggi `dfam.json`, correggi gli errori, esamina gli avvisi e ottieni l'approvazione umana prima di `u1 handoff`. Nessuna stampa automatica.
