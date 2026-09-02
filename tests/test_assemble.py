from pathlib import Path
import json
import sys
import zipfile

import trimesh

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from u1tools.assemble import assemble, handoff  # noqa: E402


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
                        "color": "#FF0000",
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
        model = z.read("3D/3dmodel.model").decode("utf-8")
    assert 'unit="millimeter"' in model
    assert "T0_box" in model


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
