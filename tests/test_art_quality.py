import json
import sys
from pathlib import Path

import numpy as np
import pytest
import trimesh
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from u1tools import preview  # noqa: E402
from u1tools.dfam import validate_mesh  # noqa: E402
from u1tools.profile import PrinterProfile  # noqa: E402


def _toolmap(tmp_path):
    base = trimesh.creation.box(extents=[80, 60, 10])
    wing = trimesh.creation.box(extents=[3, 3, 0.4])
    wing.apply_translation([8, 10, 5.2])
    base.export(tmp_path / "base.stl")
    wing.export(tmp_path / "wing.stl")
    path = tmp_path / "toolmap.json"
    path.write_text(json.dumps({"objects": [
        {"path": "base.stl", "tool": "T0", "color": "#C02020"},
        {"path": "wing.stl", "tool": "T1", "color": "#2020C0"},
    ]}), encoding="utf-8")
    return path


def test_toolmap_checks_small_features_and_whole_envelope(tmp_path):
    src = _toolmap(tmp_path)
    report = validate_mesh(src, profile=PrinterProfile())
    assert not report["ok"]
    assert report["extents_mm"] == [80, 60, 10.4]
    assert report["bodies"][1]["min_wall_mm"] == pytest.approx(0.4)
    assert report["bodies"][1]["touchscreen"] == "Toolhead 2"
    assert any(i["code"] == "thin_wall" and "wing" in i["detail"] for i in report["issues"])

    narrow = PrinterProfile(extruders=1, safe_bed_mm=[55, 55, 55])
    codes = {i["code"] for i in validate_mesh(src, profile=narrow)["issues"]}
    assert {"invalid_tool", "bbox_exceeds_volume"} <= codes


def test_mesh_preview_preserves_depth_and_registration_without_openscad(tmp_path, monkeypatch):
    monkeypatch.setattr(preview, "which_openscad", lambda: pytest.fail("unnecessary OpenSCAD lookup"))
    src = _toolmap(tmp_path)
    result = preview.render_views(src, tmp_path, ["top", "bottom", "iso", "rear"], size="240,180")
    assert result["ok"], result
    with Image.open(result["images"]["top"]) as img:
        assert img.size == (240, 180)
        red, _, blue = img.getpixel((141, 63))
        assert blue > red
        red, _, blue = img.getpixel((120, 90))
        assert red > blue
    with Image.open(result["images"]["bottom"]) as img:
        pixels = np.asarray(img, dtype=int)
        assert not (pixels[:, :, 2] > pixels[:, :, 0] + 30).any()
    assert not preview.render_views(src, tmp_path, [".."], "256,128")["ok"]
    assert not preview.render_views(src, tmp_path, ["front"], "512,99999999")["ok"]


def test_curved_sphere_is_not_a_flat_contact_and_needs_roof_review(tmp_path):
    src = tmp_path / "sphere.stl"
    trimesh.creation.icosphere(subdivisions=5, radius=25).export(src)
    report = validate_mesh(src, profile=PrinterProfile(nozzle_mm=0.6))
    assert report["ok"], report
    assert report["min_wall_mm"] == pytest.approx(50, abs=0.1)
    assert report["bed_contact_area_mm2"] == 0
    assert {"small_bed_contact", "overhangs"} <= {issue["code"] for issue in report["issues"]}
    strategy = report["decorative_strategy"]
    assert strategy["detail_layer_mm"] == 0.18
    assert strategy["top_bottom_layers"] * 0.18 >= 1.2
    assert "0%" in strategy["hollow"] and "crown" in strategy["hollow"]
    result = preview.render_views(src, tmp_path, ["iso"], size="240,180")
    assert result["ok"], result
    with Image.open(result["images"]["iso"]) as image:
        assert len(image.getcolors(maxcolors=65536)) > 50


def test_threshold_thickness_is_measured_from_the_surface(tmp_path):
    src = tmp_path / "wall.stl"
    trimesh.creation.box(extents=[10, 10, 0.8]).export(src)
    report = validate_mesh(src, profile=PrinterProfile())
    assert report["ok"], report
    assert report["min_wall_mm"] == 0.8
