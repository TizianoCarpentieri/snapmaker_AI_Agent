---
name: rodin-mcp
description: Generare modelli 3D organici ad alta qualità tramite Hyper3D Rodin MCP (o @hyper3d/cli) con verifica capacità PC, setup guidato, autenticazione OAuth, consenso esplicito sul piano dettagliato, verifica locale u1 (7 viste + DfAM + eventuali fix CAD/mesh) e consegna .3mf ottimizzata per lo slicer dell'utente.
---

# Generazione 3D con Hyper3D Rodin MCP (Opt-in Guidato)

Leggi sempre `AGENTS.md`, `docs/KNOWLEDGE.md` e [u1-pipeline](../u1-pipeline/SKILL.md). Questa skill entra in gioco quando l'utente vuole creare un modello organico, una scultura, un personaggio o un oggetto da foto/concept e desidera valutare o usare **Hyper3D Rodin** (via server MCP ufficiale o `@hyper3d/cli`) combinato con i controlli deterministici locali di `u1`.

## Passo 1 — Verifica onesta delle capacità del PC

Esegui prima:

```bash
python scripts/u1 doctor
python scripts/u1 route photo --engine rodin-mcp   # oppure: u1 route organic --engine rodin-mcp
```

Leggi il blocco `capabilities` di `u1 doctor` e spiega all'utente in parole semplici cosa può fare il suo PC:
1. **Generazione AI 3D locale (`local_ai3d`, `local_gpu_vram_mib`):** se manca una GPU NVIDIA adeguata (o per sculture/volti/personaggi dove i modelli locali open-weights faticano su profili, mani e retro), proponi apertamente **Hyper3D Rodin MCP** spiegando che offre qualità 360° superiore anche su PC senza GPU dedicata.
2. **CAD locale (`cad`: OpenSCAD / build123d):** sempre preferibile per quote meccaniche, basette tornite, incastri, fori e modifiche dimensionali sul modello generato.
3. **Verifica e correzione locale (`image_and_mesh_verification`):** `u1 preview` (7 viste incluso `bottom.png`), `u1 dfam`, `u1 mesh` (base piana `Z=0`, repair, booleane, split), `u1 eval` e `u1 mv-check` girano su CPU su qualunque PC.
4. **Stato Rodin MCP (`rodin_mcp`):** controlla sia `ai3d.rodin_mcp` sia gli eventuali tool MCP `hyper3d` già attivi nel tuo harness.

## Passo 2 — Configurazione guidata e Autenticazione (se manca)

- **Se Rodin MCP NON è ancora configurato nel client dell'utente:**
  1. Proponi di configurare il server ufficiale Streamable HTTP **`https://api.hyper3d.com/api/mcp`** (OAuth, scope `rodin:generate rodin:read`), oppure la CLI **`@hyper3d/cli`** (`npm install -g @hyper3d/cli`).
  2. Fornisci lo snippet esatto per l'harness usato dall'utente (es. `mcp_config.json` su Antigravity / Cursor / Claude Desktop, `claude mcp add --transport http hyper3d https://api.hyper3d.com/api/mcp` su Claude Code, oppure `[mcp_servers.hyper3d]` su Codex):
     ```json
     {
       "mcpServers": {
         "hyper3d": {
           "serverUrl": "https://api.hyper3d.com/api/mcp"
         }
       }
     }
     ```
     *(Nota: alcuni client usano `"url"` al posto di `"serverUrl"` — consulta la sintassi del client dell'utente prima di incollare.)*
  3. Attendi che l'utente confermi la configurazione e completi il login OAuth nel browser (oppure `hyper3d auth` per la CLI).
- **Se Rodin MCP È configurato ma non autenticato:** avvisa l'utente e attendi che completi l'autorizzazione OAuth (non aggirare mai autenticazioni e non chiedere token in chat).

## Passo 3 — Piano dettagliato e consenso obbligatorio (prima di ogni spesa)

**Mai avviare una chiamata a pagamento senza OK esplicito per quel singolo lavoro.** Prima di chiamare `rodin_generate` / `rodin_generate_agentic` / `rodin_generate_bang` (o `hyper3d generate`), presenta un **piano chiaro e su misura per il caso dell'utente**:
1. **Input:** quali immagini/foto o concept 2D approvati verranno caricati su Hyper3D Rodin (e se prima conviene preparare/normalizzare le viste in locale).
2. **Generazione:** modalità scelta (es. Rodin Gen-2.5, single-view o multi-view, eventuali parti separate con `bang` se servono colori/pezzi distinti) e nota chiara che consuma crediti del proprio account Hyper3D.
3. **Verifica e rifinitura locale (`u1`):** import del file `.stl`/`.glb`/`.obj` scaricato in `models/<nome>/`, taglio/livellamento base piana a `Z=0` se serve (i modelli Rodin spesso hanno fondo curvo con `bed_contact_area_mm2 = 0`), eventuali modifiche CAD (`OpenSCAD`/`build123d` + `u1 mesh boolean`), controllo visivo su **tutte e 7 le viste** (`u1 preview`) e `u1 dfam`.
4. **Consegna `.3mf` + 3 varianti slicer:** impacchettamento `.3mf` per la stampante attiva e proposta delle **3 varianti di stampa** calibrate sullo slicer scelto dall'utente (vedi [slicing-orca](../slicing-orca/SKILL.md)).

Attendi un **OK esplicito** dell'utente prima di invocare Rodin.

## Passo 4 — Post-generazione deterministica, controllo visivo e slicer

1. Salva la mesh scaricata in `models/<nome>/rodin_raw.<ext>` (conserva sempre l'originale senza sovrascriverlo).
2. Controlla orientamento Z-up, scala in mm (`--height-mm`), chiusura `watertight`, appoggio piatto sul piatto (`bed_contact_area_mm2 >= 16 mm²`) e spessori (`min_wall_mm`) con:
   ```bash
   python scripts/u1 mesh inspect models/<nome>/rodin_raw.stl
   python scripts/u1 preview models/<nome>/part.stl -d models/<nome>/preview --views iso,front,right,rear,left,top,bottom
   python scripts/u1 dfam models/<nome>/part.stl
   ```
3. **Mostra le anteprime all'utente (inclusi profili, retro e `bottom.png`)** e ottieni approvazione visiva prima di `u1 handoff`. Se servono fori, basette tornite o rinforzi, usa il CAD locale senza rigenerare a pagamento.
4. Una volta approvato il modello ed esportato `models/<nome>/part.3mf`, chiedi/conferma lo **slicer di destinazione** e segui la sezione **Ottimizzazione Slicer-Aware (3 varianti)** in [slicing-orca](../slicing-orca/SKILL.md).
