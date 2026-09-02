from pathlib import Path
import sys

import trimesh

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from u1tools.dfam import validate_mesh  # noqa: E402
from u1tools.doctor import collect  # noqa: E402

SKILLS = (
    "u1-pipeline",
    "compiling-cad",
    "inspecting-geometry",
    "validating-dfam",
    "assembling-3mf",
    "slicing-orca",
    "controlling-u1",
    "checking-environment",
)


def test_universal_layout():
    assert (ROOT / "agent.md").is_file()
    assert (ROOT / "AGENTS.md").is_file()
    assert (ROOT / "docs" / "REQUIREMENTS.md").is_file()
    assert not (ROOT / ".claude").exists()
    assert not (ROOT / ".cursor").exists()
    assert not (ROOT / ".grok").exists()
    for name in SKILLS:
        assert (ROOT / "skills" / name / "SKILL.md").is_file()


def test_doctor_finds_knowledge():
    report = collect()
    assert report["knowledge"]["agent_md"] is True
    assert report["knowledge"]["quick_start_md"] is True
    assert all(report["knowledge"]["skills"].values())


def test_dfam_accepts_small_watertight_box(tmp_path):
    mesh = trimesh.creation.box(extents=(20.0, 20.0, 8.0))
    stl = tmp_path / "box.stl"
    mesh.export(stl)
    report = validate_mesh(stl)
    assert report["watertight"] is True
    assert report["fits_safe_250"] is True
    assert report["ok"] is True


def test_dfam_rejects_oversize(tmp_path):
    mesh = trimesh.creation.box(extents=(300.0, 20.0, 20.0))
    stl = tmp_path / "wide.stl"
    mesh.export(stl)
    report = validate_mesh(stl)
    assert report["ok"] is False
    codes = {i["code"] for i in report["issues"]}
    assert "bbox_exceeds_volume" in codes
