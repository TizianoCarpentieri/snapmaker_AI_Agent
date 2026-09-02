from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root

CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
</Types>
"""

RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Target="/3D/3dmodel.model"
    Id="rel0"
    Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>
"""

VALID_TOOLS = ("T0", "T1", "T2", "T3")


def _load_stl_triangles(path: Path) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]:
    import trimesh

    mesh = trimesh.load(path, force="mesh")
    if not isinstance(mesh, trimesh.Trimesh):
        raise ValueError(f"{path} is not a triangle mesh")
    vertices = [tuple(float(x) for x in v) for v in mesh.vertices]
    faces = [tuple(int(i) for i in f) for f in mesh.faces]
    return vertices, faces


def _hex_to_rgb(color: str) -> tuple[float, float, float]:
    c = color.strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return (0.8, 0.8, 0.8)
    r = int(c[0:2], 16) / 255.0
    g = int(c[2:4], 16) / 255.0
    b = int(c[4:6], 16) / 255.0
    return r, g, b


def assemble(toolmap_path: Path, out: Path) -> dict:
    spec = json.loads(toolmap_path.read_text(encoding="utf-8"))
    objects = spec.get("objects") or spec.get("parts") or []
    if not objects:
        return {"ok": False, "tool": "u1-assemble", "error": "toolmap has no objects[]"}
    if len(objects) > 4:
        return {
            "ok": False,
            "tool": "u1-assemble",
            "error": f"{len(objects)} objects; U1 allows max 4 filaments per plate (T0–T3)",
        }

    used_tools: list[str] = []
    model_objects: list[str] = []
    basemats: list[str] = []
    build_items: list[str] = []
    report = []

    for i, obj in enumerate(objects, start=1):
        tool = str(obj.get("tool", f"T{i-1}")).upper()
        if tool not in VALID_TOOLS:
            return {"ok": False, "tool": "u1-assemble", "error": f"invalid tool {tool}; use T0–T3"}
        if tool in used_tools:
            return {"ok": False, "tool": "u1-assemble", "error": f"duplicate tool {tool}"}
        used_tools.append(tool)
        stl = Path(obj["path"])
        if not stl.is_file():
            stl = (toolmap_path.parent / obj["path"]).resolve()
        if not stl.is_file():
            return {"ok": False, "tool": "u1-assemble", "error": f"missing STL: {obj.get('path')}"}
        name = obj.get("name") or stl.stem
        material = obj.get("material") or "PLA"
        color = obj.get("color") or "#888888"
        r, g, b = _hex_to_rgb(str(color))
        vertices, faces = _load_stl_triangles(stl)
        v_xml = "\n".join(f'         <vertex x="{x:.5f}" y="{y:.5f}" z="{z:.5f}" />' for x, y, z in vertices)
        t_xml = "\n".join(
            f'         <triangle v1="{a}" v2="{b_}" v3="{c}" pid="1" p1="{i-1}" />' for a, b_, c in faces
        )
        obj_id = i
        model_objects.append(
            f'''    <object id="{obj_id}" name="{escape(f"{tool}_{name}")}" type="model">
      <mesh>
        <vertices>
{v_xml}
        </vertices>
        <triangles>
{t_xml}
        </triangles>
      </mesh>
    </object>'''
        )
        basemats.append(
            f'      <base name="{escape(f"{tool} {material} {name}")}" '
            f'displaycolor="{r:.3f} {g:.3f} {b:.3f}" />'
        )
        build_items.append(f'    <item objectid="{obj_id}" />')
        report.append(
            {
                "id": obj_id,
                "name": name,
                "tool": tool,
                "klipper": {"T0": "extruder", "T1": "extruder1", "T2": "extruder2", "T3": "extruder3"}[tool],
                "touchscreen": {"T0": "Toolhead 1", "T1": "Toolhead 2", "T2": "Toolhead 3", "T3": "Toolhead 4"}[tool],
                "material": material,
                "color": color,
                "triangles": len(faces),
                "src": str(stl),
            }
        )

    model_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="en-US"
  xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
  xmlns:m="http://schemas.microsoft.com/3dmanufacturing/material/2015/02">
  <metadata name="Application">AgentStampanteU1</metadata>
  <metadata name="Title">{escape(spec.get("title") or toolmap_path.stem)}</metadata>
  <resources>
    <basematerials id="1">
{chr(10).join(basemats)}
    </basematerials>
{chr(10).join(model_objects)}
  </resources>
  <build>
{chr(10).join(build_items)}
  </build>
</model>
'''
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES)
        z.writestr("_rels/.rels", RELS)
        z.writestr("3D/3dmodel.model", model_xml)
        z.writestr(
            "Metadata/toolmap.json",
            json.dumps({"objects": report}, indent=2),
        )

    sidecar = out.with_suffix(".toolmap.json")
    sidecar.write_text(json.dumps({"objects": report}, indent=2), encoding="utf-8")
    return {
        "ok": True,
        "tool": "u1-assemble",
        "output": str(out),
        "sidecar": str(sidecar),
        "objects": report,
        "hint": (
            "Generic 3MF carries named bodies (T0_…). Snapmaker Orca may still need "
            "per-object extruder assignment in the GUI. Do not invent G-code."
        ),
    }


HANDOFF_IT = """# Apri questo file in Snapmaker Orca

Questo è il file da stampare sulla Snapmaker U1. Non serve G-code: Orca lo crea lui.

## File da aprire

- `{threemf}`

(Se Orca storce il naso sul 3MF, apri invece `{stl}`.)

## Cosa fare, in ordine

1. Sul computer **vicino alla stampante**, apri **Snapmaker Orca**.
2. Menu **File → Import** (oppure trascina il file nella finestra).
3. In alto a sinistra, stampante: **Snapmaker U1** (ugello 0.4 mm se non hai cambiato gli ugelli).
4. Controlla i filamenti: questo pezzo usa **{tool}** = {touchscreen} = **{material}** {color}.
5. Gira il pezzo se la faccia piatta non sta sul piatto. Clicca **Slice Plate**.
6. **Upload and Print** se Orca è collegato alla U1, oppure **Export G-code** e copialo su USB.

## Non fare

- Non aprire il file in Cura, PrusaSlicer, Bambu Studio o Luban.
- Non inventare temperature a mano: usa i preset U1.
- Massimo 4 colori per piatto. Questo job: {n_tools} slot.

Mappa testine: T0 = Toolhead 1, T1 = Toolhead 2, T2 = Toolhead 3, T3 = Toolhead 4.
"""


def handoff(
    stl: Path,
    out_dir: Path,
    *,
    tool: str = "T0",
    material: str = "PLA",
    color: str = "#CCCCCC",
    name: str | None = None,
) -> dict:
    """Package one STL into the folder the human takes to Snapmaker Orca."""
    tool = tool.upper()
    if tool not in VALID_TOOLS:
        return {"ok": False, "tool": "u1-handoff", "error": f"invalid tool {tool}"}
    if not stl.is_file():
        return {"ok": False, "tool": "u1-handoff", "error": f"missing STL: {stl}"}
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = name or stl.stem
    dest_stl = out_dir / "part.stl"
    dest_stl.write_bytes(stl.read_bytes())
    toolmap = out_dir / "toolmap.json"
    spec = {
        "title": stem,
        "objects": [
            {
                "path": "part.stl",
                "name": stem,
                "tool": tool,
                "material": material,
                "color": color,
            }
        ],
    }
    toolmap.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    dest_3mf = out_dir / "part.3mf"
    assembled = assemble(toolmap, dest_3mf)
    if not assembled.get("ok"):
        assembled["tool"] = "u1-handoff"
        return assembled
    touch = {"T0": "Toolhead 1", "T1": "Toolhead 2", "T2": "Toolhead 3", "T3": "Toolhead 4"}[tool]
    card = out_dir / "APRI_IN_ORCA.md"
    card.write_text(
        HANDOFF_IT.format(
            threemf=str(dest_3mf.resolve()),
            stl=str(dest_stl.resolve()),
            tool=tool,
            touchscreen=touch,
            material=material,
            color=color,
            n_tools=1,
        ),
        encoding="utf-8",
    )
    return {
        "ok": True,
        "tool": "u1-handoff",
        "output": str(dest_3mf),
        "stl": str(dest_stl),
        "card": str(card),
        "objects": assembled.get("objects"),
        "hint": (
            "Give the human part.3mf and APRI_IN_ORCA.md. "
            "Do not mention Moonraker unless they asked. Open in Snapmaker Orca."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    p = argparse.ArgumentParser(prog="u1 assemble")
    p.add_argument("toolmap", type=Path, help="JSON map of STL bodies → T0–T3")
    p.add_argument("-o", "--out", type=Path, required=True)
    args = p.parse_args(argv)
    return emit(assemble(args.toolmap, args.out))


def main_handoff(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    p = argparse.ArgumentParser(prog="u1 handoff")
    p.add_argument("stl", type=Path)
    p.add_argument("-d", "--dir", type=Path, required=True, help="output folder (e.g. models/nome)")
    p.add_argument("--tool", default="T0")
    p.add_argument("--material", default="PLA")
    p.add_argument("--color", default="#CCCCCC")
    p.add_argument("--name", default=None)
    args = p.parse_args(argv)
    return emit(
        handoff(args.stl, args.dir, tool=args.tool, material=args.material, color=args.color, name=args.name)
    )
