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

Funziona anche su `.scad`. PNG in `preview/`.

## Come leggere

- Carica **iso** per primo. Aggiungi un’ortogonale solo se serve (foro, sbalzo, “è vuoto dentro?”).
- Cerca: boolean fallita (corpi che si attraversano o non si sottraggono), pezzo “in aria”, faccia piccola sul piatto, scala palesemente sbagliata.
- Se la forma non matcha il brief → torna a `compiling-cad` (outer loop). Non dichiarare successo.

Senza OpenSCAD non c’è preview: `checking-environment`.
