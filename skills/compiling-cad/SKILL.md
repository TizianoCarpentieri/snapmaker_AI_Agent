---
name: compiling-cad
description: Use when writing or repairing OpenSCAD/build123d/CadQuery, when compile fails with syntax, CGAL, boolean, or traceback errors, or when exporting STL/3MF from code. Slash: /compiling-cad
---

# Compiling CAD (inner loop)

Il compilatore è la sandbox. L’LLM scrive **codice**, lo strumento produce la mesh.

## Comando

```bash
python scripts/u1 compile models/<nome>/part.scad -o models/<nome>/part.stl
```

Python CAD: lo script deve scrivere la mesh su `sys.argv[1]` (o `$U1_COMPILE_OUT`).

```bash
python scripts/u1 compile models/<nome>/part.py -o models/<nome>/part.stl
```

Stdout = un JSON. `ok: false` → usa `error` / `stderr` per la correzione. Non unire stderr nello stdout (`2>&1`) prima del parse.

## Regole

- Verifica `doctor.openscad.ok` per OpenSCAD. Per build123d richiedi `doctor.build123d`, altrimenti usa `u1 setup-pack cad`. `ok_for_build123d` riguarda solo la versione Python. CadQuery richiede installazione separata.
- Parametrico: quote in testa al file, millimetri, niente magie.
- Max **3** tentativi sullo stesso errore. Poi `HUMAN_REVIEW`.
- Non “aggiustare” un STL a mano. Non inventare vertici.

OpenSCAD assente → `checking-environment`, non un fallback “scrivo l’STL io”.
