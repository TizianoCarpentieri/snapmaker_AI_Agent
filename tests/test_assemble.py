from pathlib import Path
import json
import sys
import xml.etree.ElementTree as ET
import zipfile

import trimesh

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from u1tools.assemble import assemble, handoff  # noqa: E402
from u1tools.profile import PrinterProfile  # noqa: E402


def test_handoff_prefers_reviewed_toolmap_sibling(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "parts"
    source.mkdir()
    trimesh.creation.box().export(tmp_path / "body.stl")
    trimesh.creation.icosphere().export(source / "body.stl")
    toolmap = source / "toolmap.json"
    toolmap.write_text(json.dumps({"objects": [{"path": "body.stl", "tool": "T0"}]}))
    result = handoff(toolmap, tmp_path / "out", profile=PrinterProfile())
    assert result["ok"] and Path(result["stl"]).read_bytes() == (source / "body.stl").read_bytes()


def test_assemble_writes_valid_3mf(tmp_path):
    mesh = trimesh.creation.box(extents=(20.0, 10.0, 8.0))
    stl = tmp_path / "box.stl"
    mesh.export(stl)
    toolmap = tmp_path / "toolmap.json"
    toolmap.write_text(
        json.dumps(
            {
                "title": "box",
                "objects": [
                    {
                        "path": "box.stl",
                        "name": "box",
                        "tool": "T0",
                        "material": "PLA",
                        "color": "#ff0000",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    out = tmp_path / "box.3mf"
    report = assemble(toolmap, out)
    assert report["ok"] is True
    assert out.is_file()
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        assert "[Content_Types].xml" in names
        assert "_rels/.rels" in names
        assert "3D/3dmodel.model" in names
        assert "Metadata/model_settings.config" in names
        model = z.read("3D/3dmodel.model").decode("utf-8")
        settings = z.read("Metadata/model_settings.config").decode("utf-8")

    assert 'unit="millimeter"' in model
    assert "T0_box" in model
    # Fix B6: valid 3MF Core #RRGGBB hex displaycolor and unique resource IDs (basematerials=1, object=2)
    assert 'displaycolor="#FF0000"' in model
    assert '<basematerials id="1">' in model
    assert '<object id="2"' in model
    assert '<item objectid="2"' in model
    # Real Orca/Bambu/Prusa extruder mapping in model_settings.config
    root_cfg = ET.fromstring(settings)
    obj_el = root_cfg.find("object")
    assert obj_el is not None
    assert obj_el.attrib["id"] == "2"
    ext_meta = [m.attrib["value"] for m in obj_el.findall("metadata") if m.attrib.get("key") == "extruder"]
    assert ext_meta == ["1"]


def test_assemble_supports_multiple_bodies_sharing_extruder_and_enforces_limit(tmp_path):
    stl1 = tmp_path / "body1.stl"
    stl2 = tmp_path / "body2.stl"
    stl3 = tmp_path / "accent.stl"
    trimesh.creation.box(extents=(10, 10, 10)).export(stl1)
    trimesh.creation.box(extents=(10, 10, 5)).export(stl2)
    trimesh.creation.box(extents=(5, 5, 5)).export(stl3)

    toolmap = tmp_path / "tm.json"
    toolmap.write_text(
        json.dumps(
            {
                "title": "multi",
                "objects": [
                    {"path": "body1.stl", "name": "box", "tool": "T0", "material": "PLA", "color": "#111111"},
                    {"path": "body2.stl", "name": "lid", "tool": "T0", "material": "PLA", "color": "#111111"},
                    {"path": "accent.stl", "name": "logo", "tool": "T1", "material": "PETG", "color": "#FFFFFF"},
                ],
            }
        ),
        encoding="utf-8",
    )
    out = tmp_path / "multi.3mf"
    rep = assemble(toolmap, out)
    assert rep["ok"] is True
    assert len(rep["objects"]) == 3
    assert [o["id"] for o in rep["objects"]] == [2, 3, 4]
    assert [o["extruder_1based"] for o in rep["objects"]] == [1, 1, 2]

    # Single-extruder printer must reject T1
    single = PrinterProfile(name="Single", extruders=1)
    rep_fail = assemble(toolmap, tmp_path / "fail.3mf", profile=single)
    assert rep_fail["ok"] is False
    assert "T1" in rep_fail["error"]


def test_handoff_writes_orca_card(tmp_path):
    mesh = trimesh.creation.box(extents=(12.0, 12.0, 12.0))
    stl = tmp_path / "cube.stl"
    mesh.export(stl)
    dest = tmp_path / "job"
    report = handoff(stl, dest, tool="T0", material="PETG", name="cube")
    assert report["ok"] is True
    assert (dest / "part.3mf").is_file()
    assert (dest / "part.stl").is_file()
    card = (dest / "APRI_IN_ORCA.md").read_text(encoding="utf-8")
    assert "Snapmaker Orca" in card
    assert "T0" in card
    assert "PETG" in card


def test_handoff_multibody_and_prusaslicer_card(tmp_path):
    stl1 = tmp_path / "base.stl"
    stl2 = tmp_path / "top.stl"
    trimesh.creation.box(extents=(20, 20, 5)).export(stl1)
    trimesh.creation.box(extents=(10, 10, 5)).export(stl2)

    tm = tmp_path / "toolmap.json"
    tm.write_text(
        json.dumps(
            {
                "title": "bicolor",
                "objects": [
                    {"path": "base.stl", "name": "base", "tool": "T0", "material": "PLA", "color": "#222222"},
                    {"path": "top.stl", "name": "top", "tool": "T1", "material": "PLA", "color": "#00AAFF"},
                ],
            }
        ),
        encoding="utf-8",
    )
    prusa_prof = PrinterProfile(
        id="prusa-multi",
        name="Prusa XL",
        vendor="prusa",
        extruders=2,
        slicer={"type": "prusaslicer", "bin": "", "machine_profile": "", "process_profile": "", "filament_profiles": []},
    )
    dest = tmp_path / "handoff_multi"
    rep = handoff(tm, dest, profile=prusa_prof)
    assert rep["ok"] is True
    assert (dest / "part.3mf").is_file()
    card_path = dest / "APRI_IN_PRUSASLICER.md"
    assert card_path.is_file()
    card = card_path.read_text(encoding="utf-8")
    assert "PrusaSlicer" in card
    assert "Prusa XL" in card
    assert "T0" in card and "T1" in card
    assert "Non aprire questo file in Snapmaker Luban" not in card
