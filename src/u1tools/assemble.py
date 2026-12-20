from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from u1tools.iojson import emit
from u1tools.paths import SLICER_DISPLAY_NAMES, load_dotenv, repo_root
from u1tools.profile import PrinterProfile, load_profile

CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
  <Default Extension="config" ContentType="application/xml"/>
  <Default Extension="json" ContentType="application/json"/>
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

SLICER_CARD_FILENAMES = {
    "snapmaker-orca": "APRI_IN_ORCA.md",
    "orcaslicer": "APRI_IN_ORCA.md",
    "bambu-studio": "APRI_IN_BAMBU_STUDIO.md",
    "prusaslicer": "APRI_IN_PRUSASLICER.md",
    "cura": "APRI_IN_CURA.md",
}


def _load_stl_triangles(path: Path) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]:
    import trimesh

    mesh = trimesh.load(path, force="mesh")
    if isinstance(mesh, trimesh.Scene):
        mesh = mesh.dump(concatenate=True)
    if not isinstance(mesh, trimesh.Trimesh):
        raise ValueError(f"{path} is not a triangle mesh")
    vertices = [tuple(float(x) for x in v) for v in mesh.vertices]
    faces = [tuple(int(i) for i in f) for f in mesh.faces]
    return vertices, faces


def normalize_hex_color(color: str) -> str:
    """Return a 3MF Core compliant #RRGGBB uppercase hex color string."""
    c = str(color or "").strip().lstrip("#")
    if len(c) == 3 and all(ch in "0123456789abcdefABCDEF" for ch in c):
        c = "".join(ch * 2 for ch in c)
    if len(c) == 8 and all(ch in "0123456789abcdefABCDEF" for ch in c):
        return "#" + c.upper()
    if len(c) == 6 and all(ch in "0123456789abcdefABCDEF" for ch in c):
        return "#" + c.upper()
    return "#CCCCCC"


def _parse_tool_index(tool: str) -> int | None:
    t = tool.strip().upper()
    if t.startswith("T") and t[1:].isdigit():
        return int(t[1:])
    return None


def _resolve_part(toolmap: Path, path: str) -> Path:
    """Prefer the sibling verified in preview and DfAM over an unrelated CWD file."""
    relative = toolmap.parent / path
    return (relative if relative.is_file() else Path(path)).resolve()


def _build_model_settings_xml(entries: list[dict[str, Any]]) -> str:
    """Build OrcaSlicer / Snapmaker Orca / Bambu Studio / PrusaSlicer model_settings.config."""
    blocks: list[str] = []
    for item in entries:
        obj_id = item["id"]
        ext_1based = item["extruder_1based"]
        label = escape(f"{item['tool']}_{item['name']}")
        blocks.append(
            f'''  <object id="{obj_id}">
    <metadata key="name" value="{label}"/>
    <metadata key="extruder" value="{ext_1based}"/>
    <part id="1" subtype="normal_part">
      <metadata key="name" value="{label}"/>
      <metadata key="extruder" value="{ext_1based}"/>
    </part>
  </object>'''
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<config>\n"
        + "\n".join(blocks)
        + "\n</config>\n"
    )


def assemble(
    toolmap_path: Path,
    out: Path,
    *,
    profile: PrinterProfile | None = None,
    max_extruders: int | None = None,
) -> dict[str, Any]:
    if profile is None:
        profile, _, _ = load_profile()

    max_ext = max(1, int(max_extruders if max_extruders is not None else profile.extruders))
    spec = json.loads(toolmap_path.read_text(encoding="utf-8"))
    objects = spec.get("objects") or spec.get("parts") or []
    if not objects:
        return {"ok": False, "tool": "u1-assemble", "error": "toolmap has no objects[]"}

    valid_tools = tuple(f"T{i}" for i in range(max_ext))
    distinct_tools: list[str] = []
    model_objects: list[str] = []
    basemats: list[str] = []
    build_items: list[str] = []
    report: list[dict[str, Any]] = []

    # 3MF Core spec requires unique resource IDs across <basematerials> and <object>.
    # basematerials occupies id="1", so objects start at id="2".
    for idx, obj in enumerate(objects):
        tool = str(obj.get("tool", f"T{min(idx, max_ext - 1)}")).upper()
        tool_idx = _parse_tool_index(tool)
        if tool_idx is None or tool not in valid_tools:
            return {
                "ok": False,
                "tool": "u1-assemble",
                "error": (
                    f"invalid tool {tool} for {profile.name} "
                    f"(supports {max_ext} extruder{'s' if max_ext > 1 else ''}: {', '.join(valid_tools)})"
                ),
            }
        if tool not in distinct_tools:
            distinct_tools.append(tool)
        if len(distinct_tools) > max_ext:
            return {
                "ok": False,
                "tool": "u1-assemble",
                "error": f"{len(distinct_tools)} distinct filaments exceed {profile.name} limit ({max_ext})",
            }

        stl = _resolve_part(toolmap_path, obj["path"])
        if not stl.is_file():
            return {"ok": False, "tool": "u1-assemble", "error": f"missing STL: {obj.get('path')}"}

        name = str(obj.get("name") or stl.stem)
        material = str(obj.get("material") or "PLA")
        hex_color = normalize_hex_color(str(obj.get("color") or "#CCCCCC"))
        vertices, faces = _load_stl_triangles(stl)

        obj_id = idx + 2
        v_xml = "\n".join(f'          <vertex x="{x:.5f}" y="{y:.5f}" z="{z:.5f}" />' for x, y, z in vertices)
        t_xml = "\n".join(
            f'          <triangle v1="{a}" v2="{b_}" v3="{c}" pid="1" p1="{idx}" />' for a, b_, c in faces
        )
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
            f'      <base name="{escape(f"{tool} {material} {name}")}" displaycolor="{hex_color}" />'
        )
        build_items.append(f'    <item objectid="{obj_id}" />')

        tinfo = profile.tool_info(tool)
        report.append(
            {
                "id": obj_id,
                "name": name,
                "tool": tool,
                "extruder_1based": tool_idx + 1,
                "klipper": tinfo["klipper"],
                "touchscreen": tinfo["display"],
                "material": material,
                "color": hex_color,
                "triangles": len(faces),
                "src": str(stl),
            }
        )

    model_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="en-US"
  xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
  xmlns:m="http://schemas.microsoft.com/3dmanufacturing/material/2015/02">
  <metadata name="Application">AgentStampante3D</metadata>
  <metadata name="Title">{escape(str(spec.get("title") or toolmap_path.stem))}</metadata>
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
    model_settings_xml = _build_model_settings_xml(report)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CONTENT_TYPES)
        z.writestr("_rels/.rels", RELS)
        z.writestr("3D/3dmodel.model", model_xml)
        z.writestr("Metadata/model_settings.config", model_settings_xml)
        z.writestr(
            "Metadata/toolmap.json",
            json.dumps({"printer": profile.name, "objects": report}, indent=2),
        )

    sidecar = out.with_suffix(".toolmap.json")
    sidecar.write_text(json.dumps({"printer": profile.name, "objects": report}, indent=2), encoding="utf-8")
    slicer_name = SLICER_DISPLAY_NAMES.get(str(profile.slicer.get("type") or ""), "il tuo slicer")
    return {
        "ok": True,
        "tool": "u1-assemble",
        "printer": profile.name,
        "output": str(out),
        "sidecar": str(sidecar),
        "distinct_tools": distinct_tools,
        "objects": report,
        "hint": (
            f"3MF ready with #RRGGBB colors and Metadata/model_settings.config extruder mapping. "
            f"Open in {slicer_name} and verify orientation before slicing. Do not invent G-code."
        ),
    }


def _render_handoff_card(
    *,
    profile: PrinterProfile,
    dest_3mf: Path,
    stl_files: list[Path],
    objects: list[dict[str, Any]],
) -> tuple[str, str]:
    slicer_type = str(profile.slicer.get("type") or "orcaslicer")
    slicer_name = SLICER_DISPLAY_NAMES.get(slicer_type, "il tuo slicer 3D")
    card_name = SLICER_CARD_FILENAMES.get(slicer_type, "APRI_NELLO_SLICER.md")

    rows = "\n".join(
        f"| `{o['name']}` | **{o['tool']}** ({o['touchscreen']}) | **{o['material']}** | `{o['color']}` |"
        for o in objects
    )
    backup_list = "\n".join(f"- `{p.resolve()}`" for p in stl_files)
    distinct_count = len({o["tool"] for o in objects})

    dont_lines: list[str] = []
    if profile.vendor == "snapmaker":
        dont_lines.append("- Non aprire questo file in Snapmaker Luban, Cura, PrusaSlicer o Bambu Studio.")
    dont_lines.append(f"- Non inventare temperature a mano: usa i preset {profile.name} (max ugello {profile.max_nozzle_temp} °C, letto {profile.max_bed_temp} °C).")
    if profile.extruders > 1:
        dont_lines.append(f"- Massimo {profile.extruders} filamenti per piatto. Questo job usa {distinct_count} slot.")
        tmap = ", ".join(f"{t['tool']} = {t['display']}" for t in profile.tool_labels[: profile.extruders])
        tool_footer = f"\nMappa estrusori: {tmap}.\n"
    else:
        tool_footer = ""

    body = f"""# Apri questo file in {slicer_name}

Questo è il modello pronto da stampare su **{profile.name}** (ugello **{profile.nozzle_mm} mm**). Non serve scrivere G-code: lo crea {slicer_name}.

## File da aprire

- `{dest_3mf.resolve()}`

(Piano B se lo slicer non importa il 3MF — file STL singoli:)
{backup_list}

## Parti e materiali

| Parte | Slot / Testina | Materiale | Colore |
| --- | --- | --- | --- |
{rows}

## Cosa fare, in ordine

1. Sul computer collegato alla stampante, apri **{slicer_name}**.
2. Menu **File → Import** (oppure trascina `part.3mf` nella finestra).
3. Controlla in alto a sinistra la stampante: **{profile.name}** (ugello **{profile.nozzle_mm} mm**).
4. Verifica i colori/estrusori nella tabella qui sopra (il 3MF include già l'assegnazione automatica).
5. Controlla che la faccia piatta del pezzo appoggi sul piatto. Clicca **Slice Plate**.
6. Invia alla stampante via rete oppure esporta il file su USB / scheda SD.

## Da ricordare

{chr(10).join(dont_lines)}
{tool_footer}"""
    return card_name, body


def _parse_part_arg(raw: str) -> dict[str, str]:
    """Parse `--part path.stl:T0:PLA:#FF0000` (handles Windows drive letters like C:\\...)."""
    # Split from the right if drive letter present
    parts = raw.split(":")
    # Rejoin Windows drive letter like C:\path
    if len(parts) >= 2 and len(parts[0]) == 1 and parts[0].isalpha() and parts[1].startswith(("\\", "/")):
        parts = [f"{parts[0]}:{parts[1]}", *parts[2:]]
    if not parts or not parts[0]:
        raise ValueError(f"invalid --part spec: {raw}")
    spec: dict[str, str] = {"path": parts[0]}
    if len(parts) >= 2 and parts[1]:
        spec["tool"] = parts[1]
    if len(parts) >= 3 and parts[2]:
        spec["material"] = parts[2]
    if len(parts) >= 4 and parts[3]:
        spec["color"] = parts[3]
    if len(parts) >= 5 and parts[4]:
        spec["name"] = parts[4]
    return spec


def handoff(
    stl_or_toolmap: Path | None,
    out_dir: Path,
    *,
    tool: str = "T0",
    material: str = "PLA",
    color: str = "#CCCCCC",
    name: str | None = None,
    parts: list[dict[str, Any]] | None = None,
    profile: PrinterProfile | None = None,
) -> dict[str, Any]:
    """Package one or more STLs (or a toolmap.json) into a ready-to-print folder for the slicer."""
    if profile is None:
        profile, _, _ = load_profile()

    out_dir.mkdir(parents=True, exist_ok=True)
    title = name or "part"
    raw_objects: list[dict[str, Any]] = []

    if parts:
        raw_objects = list(parts)
    elif stl_or_toolmap is not None:
        src = stl_or_toolmap.resolve()
        if not src.is_file():
            return {"ok": False, "tool": "u1-handoff", "error": f"missing input file: {src}"}
        if src.suffix.lower() == ".json":
            spec_in = json.loads(src.read_text(encoding="utf-8"))
            title = name or str(spec_in.get("title") or src.stem)
            for item in spec_in.get("objects") or spec_in.get("parts") or []:
                p = _resolve_part(src, item["path"])
                merged = dict(item)
                merged["path"] = str(p)
                raw_objects.append(merged)
        else:
            title = name or src.stem
            raw_objects = [
                {
                    "path": str(src),
                    "name": title,
                    "tool": tool.upper(),
                    "material": material,
                    "color": normalize_hex_color(color),
                }
            ]
    else:
        return {"ok": False, "tool": "u1-handoff", "error": "provide an STL, a toolmap.json, or --part entries"}

    if not raw_objects:
        return {"ok": False, "tool": "u1-handoff", "error": "no STL parts to package"}

    copied_stls: list[Path] = []
    staged_objects: list[dict[str, Any]] = []
    single_mode = len(raw_objects) == 1

    for idx, item in enumerate(raw_objects):
        src_stl = Path(item["path"]).resolve()
        if not src_stl.is_file():
            return {"ok": False, "tool": "u1-handoff", "error": f"missing STL: {item['path']}"}
        part_name = str(item.get("name") or src_stl.stem)
        dest_name = "part.stl" if single_mode else f"{idx + 1:02d}_{part_name}.stl"
        dest_stl = out_dir / dest_name
        if src_stl != dest_stl.resolve():
            dest_stl.write_bytes(src_stl.read_bytes())
        copied_stls.append(dest_stl)
        staged_objects.append(
            {
                "path": dest_name,
                "name": part_name,
                "tool": str(item.get("tool") or f"T{min(idx, profile.extruders - 1)}").upper(),
                "material": str(item.get("material") or material),
                "color": normalize_hex_color(str(item.get("color") or color)),
            }
        )

    toolmap = out_dir / "toolmap.json"
    toolmap.write_text(json.dumps({"title": title, "objects": staged_objects}, indent=2), encoding="utf-8")

    dest_3mf = out_dir / "part.3mf"
    assembled = assemble(toolmap, dest_3mf, profile=profile)
    if not assembled.get("ok"):
        assembled["tool"] = "u1-handoff"
        return assembled

    card_filename, card_text = _render_handoff_card(
        profile=profile,
        dest_3mf=dest_3mf,
        stl_files=copied_stls,
        objects=assembled["objects"],
    )
    card = out_dir / card_filename
    card.write_text(card_text, encoding="utf-8")

    slicer_name = SLICER_DISPLAY_NAMES.get(str(profile.slicer.get("type") or ""), "your slicer")
    return {
        "ok": True,
        "tool": "u1-handoff",
        "printer": profile.name,
        "slicer": profile.slicer.get("type"),
        "output": str(dest_3mf),
        "stl": str(copied_stls[0]),
        "stls": [str(p) for p in copied_stls],
        "card": str(card),
        "objects": assembled.get("objects"),
        "hint": (
            f"Give the human part.3mf and {card_filename}. "
            f"Open in {slicer_name} (Level 0) or proceed to `u1 slice` if user opted into Level 1/2."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    p = argparse.ArgumentParser(prog="u1 assemble")
    p.add_argument("toolmap", type=Path, help="JSON map of STL bodies → T0..Tn")
    p.add_argument("-o", "--out", type=Path, required=True)
    p.add_argument("--max-extruders", type=int, default=None, help="override extruder limit from active profile")
    p.add_argument("--profile", type=Path, default=None, help="explicit printer profile JSON path")
    args = p.parse_args(argv)
    profile, _, _ = load_profile(explicit_path=args.profile)
    return emit(assemble(args.toolmap, args.out, profile=profile, max_extruders=args.max_extruders))


def main_handoff(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    p = argparse.ArgumentParser(prog="u1 handoff")
    p.add_argument("source", type=Path, nargs="?", default=None, help="single STL file or multi-body toolmap.json")
    p.add_argument("-d", "--dir", type=Path, required=True, help="output folder (e.g. models/nome)")
    p.add_argument("--tool", default="T0")
    p.add_argument("--material", default="PLA")
    p.add_argument("--color", default="#CCCCCC")
    p.add_argument("--name", default=None)
    p.add_argument(
        "--part",
        action="append",
        default=[],
        help="repeatable multi-body spec: path.stl[:T0[:PLA[:#RRGGBB[:name]]]]",
    )
    p.add_argument("--profile", type=Path, default=None, help="explicit printer profile JSON path")
    args = p.parse_args(argv)
    profile, _, _ = load_profile(explicit_path=args.profile)
    try:
        parsed_parts = [_parse_part_arg(raw) for raw in args.part] if args.part else None
    except ValueError as exc:
        return emit({"ok": False, "tool": "u1-handoff", "error": str(exc)})
    return emit(
        handoff(
            args.source,
            args.dir,
            tool=args.tool,
            material=args.material,
            color=args.color,
            name=args.name,
            parts=parsed_parts,
            profile=profile,
        )
    )
