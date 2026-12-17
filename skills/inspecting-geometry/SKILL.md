---
name: inspecting-geometry
description: Use when a mesh compiled successfully and you need to see if the shape matches the brief — previews, camera views, proportions, missing booleans, wrong orientation. Slash: /inspecting-geometry
---

# Inspecting geometry (vision)

Le coordinate non sostituiscono una foto del solido.

```bash
python scripts/u1 preview models/<nome>/part.stl -d models/<nome>/preview
# default views: iso, top, front, right
```

Per STL, OBJ, 3MF, GLB e `toolmap.json`, il rendering ortografico usa la CPU del core, senza GPU o OpenSCAD. Per `.scad`, `.off` e `.amf` serve OpenSCAD. Per un assieme usa la mappa con i percorsi relativi alla sua cartella. L'anteprima mantiene le coordinate di tutti i corpi e mostra i colori specificati nella mappa. Le mesh senza mappa appaiono in tinta neutra.

```bash
python scripts/u1 preview models/<nome>/toolmap.json --views iso,front,rear,right,left,top,bottom --size 1200,900
```

Il limite del rendering CPU è di 4 megapixel per vista. Se una vista supera il limite di lavoro, riduci `--size` o osserva separatamente i corpi più complessi. Conserva la mesh originale.

## Come leggere

- Carica **iso** per primo. Aggiungi un’ortogonale solo se serve (foro, sbalzo, “è vuoto dentro?”).
- Cerca: boolean fallita (corpi che si attraversano o non si sottraggono), pezzo “in aria”, faccia piccola sul piatto, scala palesemente sbagliata.
- Per sculture, confronta profilo, volto, mani e spazi vuoti con le viste di riferimento o il concept approvato. Guarda anche retro e fondo, soprattutto dopo scontorno, eliminazione dei frammenti, taglio o ricampionamento.
- Se manca un dettaglio, torna al sorgente CAD, alla mesh prima della modifica o alle foto. Chiedi conferma visiva prima di `handoff`. La vista esterna non verifica spessori, intersezioni interne o ponti. Controlla `dfam` e l'anteprima per strato nello slicer.
