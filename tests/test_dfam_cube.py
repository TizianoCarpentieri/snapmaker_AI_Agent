from pathlib import Path
import sys

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from u1tools.dfam import validate_mesh  # noqa: E402
from u1tools.doctor import collect  # noqa: E402
from u1tools.profile import PrinterProfile  # noqa: E402

SKILLS = (
    "u1-pipeline",
    "compiling-cad",
    "image-to-3d",
    "creating-organic",
    "editing-mesh",
    "inspecting-geometry",
    "validating-dfam",
    "assembling-3mf",
    "slicing-orca",
    "controlling-u1",
    "checking-environment",
    "configuring-printer",
)


def test_universal_layout():
    assert (ROOT / "AGENTS.md").is_file()
    assert (ROOT / "docs" / "KNOWLEDGE.md").is_file()
    assert not (ROOT / "agent.md").exists()
    assert (ROOT / "docs" / "REQUIREMENTS.md").is_file()
    assert (ROOT / "printers" / "snapmaker_u1.json").is_file()
    assert (ROOT / "printers" / "klipper_generic.json").is_file()
    assert (ROOT / "printers" / "fdm_generic.json").is_file()
    assert not (ROOT / ".claude").exists()
    assert not (ROOT / ".cursor").exists()
    assert not (ROOT / ".grok").exists()
    for name in SKILLS:
        assert (ROOT / "skills" / name / "SKILL.md").is_file()


def test_doctor_finds_knowledge():
    report = collect()
    assert report["knowledge"]["agents_md"] is True
    assert report["knowledge"]["knowledge_md"] is True
    assert report["knowledge"]["quick_start_md"] is True
    assert all(report["knowledge"]["skills"].values())


def test_dfam_accepts_small_watertight_box(tmp_path):
    mesh = trimesh.creation.box(extents=(20.0, 20.0, 8.0))
    stl = tmp_path / "box.stl"
    mesh.export(stl)
    report = validate_mesh(stl)
    assert report["watertight"] is True
    assert report["fits_safe_250"] is True
    assert report["fits_safe_bed"] is True
    assert report["ok"] is True
    assert report["min_wall_mm"] is not None
    assert report["min_wall_mm"] >= 7.9


def test_dfam_rejects_oversize(tmp_path):
    mesh = trimesh.creation.box(extents=(300.0, 20.0, 20.0))
    stl = tmp_path / "wide.stl"
    mesh.export(stl)
    report = validate_mesh(stl)
    assert report["ok"] is False
    codes = {i["code"] for i in report["issues"]}
    assert "bbox_exceeds_volume" in codes


def test_dfam_is_deterministic(tmp_path):
    mesh = trimesh.creation.cylinder(radius=12.0, height=20.0, sections=48)
    stl = tmp_path / "cyl.stl"
    mesh.export(stl)
    r1 = validate_mesh(stl)
    r2 = validate_mesh(stl)
    assert r1["min_wall_mm"] == r2["min_wall_mm"]
    assert r1["min_wall_at_mm"] == r2["min_wall_at_mm"]
    assert r1["ok"] is True


def test_dfam_no_false_thin_wall_on_faceted_cylinder_or_bevel(tmp_path):
    # Faceted cylinder and octagonal bevel prism have sharp adjacent faces — must NOT trigger false thin_wall.
    cyl = trimesh.creation.cylinder(radius=10.0, height=15.0, sections=24)
    stl_cyl = tmp_path / "faceted_cyl.stl"
    cyl.export(stl_cyl)
    rep_cyl = validate_mesh(stl_cyl)
    assert rep_cyl["ok"] is True
    assert rep_cyl["min_wall_mm"] is not None
    assert rep_cyl["min_wall_mm"] >= 14.0

    # Octagonal solid prism (45-degree chamfered corners)
    octa = trimesh.creation.cylinder(radius=15.0, height=10.0, sections=8)
    stl_oct = tmp_path / "octa.stl"
    octa.export(stl_oct)
    rep_oct = validate_mesh(stl_oct)
    assert rep_oct["ok"] is True
    assert "thin_wall" not in {i["code"] for i in rep_oct["issues"]}


def _make_thin_plate(thickness: float, size: float = 20.0) -> trimesh.Trimesh:
    return trimesh.creation.box(extents=(size, size, thickness))


def test_dfam_catches_real_thin_wall_and_respects_nozzle(tmp_path):
    thin = _make_thin_plate(0.5)
    stl_thin = tmp_path / "thin.stl"
    thin.export(stl_thin)
    rep_thin = validate_mesh(stl_thin)
    assert rep_thin["ok"] is False
    assert "thin_wall" in {i["code"] for i in rep_thin["issues"]}
    assert rep_thin["min_wall_mm"] is not None
    assert 0.45 <= rep_thin["min_wall_mm"] <= 0.55

    # 1.0 mm wall passes on 0.4 mm nozzle (min 0.8), fails on 0.6 mm nozzle (min 1.2)
    mid = _make_thin_plate(1.0)
    stl_mid = tmp_path / "mid.stl"
    mid.export(stl_mid)
    prof_04 = PrinterProfile(nozzle_mm=0.4, min_wall_mm=0.8)
    prof_06 = PrinterProfile(nozzle_mm=0.6, min_wall_mm=1.2)
    assert validate_mesh(stl_mid, profile=prof_04)["ok"] is True
    rep_06 = validate_mesh(stl_mid, profile=prof_06)
    assert rep_06["ok"] is False
    assert "thin_wall" in {i["code"] for i in rep_06["issues"]}


def test_dfam_respects_custom_printer_bed(tmp_path):
    box = trimesh.creation.box(extents=(230.0, 20.0, 10.0))
    stl = tmp_path / "bar.stl"
    box.export(stl)
    small_printer = PrinterProfile(name="Mini 220", bed_mm=[220.0, 220.0, 220.0], safe_bed_mm=[205.0, 205.0, 210.0])
    rep = validate_mesh(stl, profile=small_printer)
    assert rep["ok"] is False
    assert rep["fits_nominal_bed"] is False
    assert "bbox_exceeds_nominal" in {i["code"] for i in rep["issues"]}
