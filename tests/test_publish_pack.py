from __future__ import annotations

import json
import zipfile
from pathlib import Path

import trimesh

from u1tools import cli
from u1tools.publish_pack import (
    _validate_etsy_filename,
    build_publish_pack,
    inspect_3mf_metadata,
    sanitize_slug,
)


def _make_sample_3mf(
    dst: Path,
    *,
    app: str = "Snapmaker_Orca-2.4.2",
    printer_id: str = "Snapmaker U1 (0.4 nozzle)",
    paint_seam: bool = True,
    paint_color: bool = False,
    with_bom: bool = True,
) -> Path:
    """Create a valid minimal 3MF with realistic slicer metadata and an off-origin box."""
    box = trimesh.creation.box(extents=[30.0, 20.0, 40.0])
    box.apply_translation([135.0, 135.0, 25.0])  # min_z = 5.0 (not grounded yet)
    raw_3mf = dst.with_suffix(".raw.3mf")
    box.export(raw_3mf, file_type="3mf")

    cfg = {
        "printer_settings_id": printer_id,
        "nozzle_diameter": ["0.4"],
        "filament_type": ["PLA"],
        "layer_height": "0.16",
        "initial_layer_print_height": "0.2",
        "wall_loops": "2",
        "sparse_infill_density": "12%",
        "sparse_infill_pattern": "lightning",
        "enable_support": "1",
        "support_type": "tree(auto)",
        "support_style": "organic",
        "support_threshold_angle": "25",
        "brim_type": "outer_only",
        "seam_position": "aligned",
    }
    cfg_bytes = json.dumps(cfg).encode("utf-8")
    if with_bom:
        cfg_bytes = b"\xef\xbb\xbf" + cfg_bytes

    with zipfile.ZipFile(raw_3mf, "r") as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "3D/3dmodel.model":
                text = data.decode("utf-8")
                meta_block = (
                    f'<metadata name="Application">{app}</metadata>\n'
                    f'<metadata name="Title">Sample Test Bust</metadata>\n'
                )
                text = text.replace("<resources>", meta_block + "<resources>", 1)
                if paint_seam:
                    text = text.replace("<triangle ", '<triangle paint_seam="1" ', 2)
                if paint_color:
                    text = text.replace("<triangle ", '<triangle paint_color="4" ', 1)
                data = text.encode("utf-8")
            zout.writestr(item, data)
        zout.writestr("Metadata/project_settings.config", cfg_bytes)
        zout.writestr("Metadata/plate_1.png", b"\x89PNG\r\n\x1a\nfake")

    raw_3mf.unlink(missing_ok=True)
    return dst


def _make_sample_gcode(dst: Path) -> Path:
    dst.write_text(
        "\n".join([
            "; printer_settings_id = Snapmaker U1 (0.4 nozzle)",
            "; gcode_flavor = klipper",
            "; layer_height = 0.16",
            "; filament_type = PLA",
            "; nozzle_diameter = 0.4",
            "; filament used [g] = 91.71, 0.00, 0.00, 0.00",
            "; total filament used [g] = 91.71",
            "; estimated printing time (normal mode) = 8h 32m 36s",
            "G90",
            "M83",
            "M104 S220",
            "M140 S60",
            "T0",
            "G1 X10 Y10 Z0.2 E1.0 F1200",
            "G1 X40 Y30 Z40.0 E5.0 F1200",
        ]) + "\n",
        encoding="utf-8",
    )
    return dst


def test_sanitize_slug_and_etsy_filename_rules():
    assert sanitize_slug("Donna Nera Oro (15cm)!") == "donna-nera-oro-15cm"
    assert _validate_etsy_filename("sculptural-bust-15cm.stl") == []
    assert _validate_etsy_filename("bad name with spaces.stl") != []
    assert _validate_etsy_filename("a" * 71 + ".stl") != []


def test_inspect_3mf_metadata_snapmaker_vs_bambu(tmp_path: Path):
    u1_3mf = _make_sample_3mf(tmp_path / "u1.3mf", app="Snapmaker_Orca-2.4.2", paint_seam=True)
    meta = inspect_3mf_metadata(u1_3mf)
    assert meta["slicer_origin"] == "Snapmaker Orca 2.4.2"
    assert meta["makerworld_print_profile_compatible"] is False
    assert meta["paint_seam_triangles"] == 2
    assert meta["print_settings"]["seam_position"] == "aligned + painted"
    assert meta["print_settings"]["layer_height_mm"] == 0.16
    assert meta["print_settings"]["infill_percent"] == 12
    assert meta["print_settings"]["support_style"] == "organic"
    assert meta["print_settings"]["brim_required"] is True

    bambu_3mf = _make_sample_3mf(
        tmp_path / "bambu.3mf",
        app="BambuStudio-2.3.6",
        printer_id="Bambu Lab P1S 0.4 nozzle",
        paint_seam=False,
        paint_color=True,
    )
    bmeta = inspect_3mf_metadata(bambu_3mf)
    assert bmeta["slicer_origin"] == "Bambu Studio 2.3.6"
    assert bmeta["makerworld_print_profile_compatible"] is True
    assert bmeta["paint_color_triangles"] == 1


def test_publish_pack_cli_end_to_end_and_policy_flags(tmp_path: Path, capsys):
    src_3mf = _make_sample_3mf(tmp_path / "sample.3mf")
    gcode = _make_sample_gcode(tmp_path / "plate_1.gcode")
    photo = tmp_path / "real_print.jpg"
    photo.write_bytes(b"\xff\xd8\xff\xe0fakejpg")
    out_dir = tmp_path / "pack"
    bundle = tmp_path / "sample-pack.zip"

    rc = cli.main([
        "publish-pack",
        str(src_3mf),
        "-d", str(out_dir),
        "--slug", "sample-bust-40mm",
        "--title", "Sample Sculptural Bust (40 mm)",
        "--gcode", str(gcode),
        "--color-mode", "hand_painted_in_photos",
        "--extra-finishing", "Hand-painted gold accents",
        "--origin-type", "ai_generated_refined",
        "--ai-geometry",
        "--ai-tool", "Rodin",
        "--human-work", "Mesh cleanup, DfAM check, print orientation, test print",
        "--photo", str(photo),
        "--privacy-checked",
        "--distribution", "makerworld_exclusive",
        "--no-renders",
        "--bundle-zip", str(bundle),
    ])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["etsy_compliant_20mb"] is True
    assert bundle.is_file()

    manifest = json.loads((out_dir / "publish_manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "1.0"
    assert manifest["geometry"]["bbox_mm"] == [30.0, 20.0, 40.0]
    assert manifest["geometry"]["watertight"] is True
    assert manifest["geometry"]["mesh_errors"] == 0
    assert manifest["print_settings"]["estimated_print_time_min"] == 513
    assert manifest["print_settings"]["estimated_filament_g"] == 91.71
    assert manifest["print_settings"]["seam_position"] == "aligned + painted"
    assert manifest["files"]["slicer_origin"] == "Snapmaker Orca 2.4.2"
    assert manifest["files"]["makerworld_print_profile_compatible"] is False
    assert manifest["media"]["has_real_print_photos"] is True

    # Exported STL must be grounded at Z=0 and centered at XY=0.
    exported_stl = trimesh.load(out_dir / manifest["files"]["stl"], force="mesh")
    assert abs(float(exported_stl.bounds[0][2])) < 1e-4
    assert abs(float((exported_stl.bounds[0][0] + exported_stl.bounds[1][0]) * 0.5)) < 1e-4

    # AI geometry excludes MakerWorld Exclusive and sets mandatory AI flags everywhere.
    mw = manifest["portal_readiness"]["makerworld"]
    assert mw["program"] == "standard"
    assert mw["aigc_flag_required"] is True
    assert mw["upload_mode"] == "raw_model_files"
    assert any("Exclusive" in b for b in mw["blockers"])
    assert manifest["portal_readiness"]["cults3d"]["made_with_ai_flag_required"] is True
    assert manifest["portal_readiness"]["printables"]["ai_tag_required"] is True
    assert manifest["portal_readiness"]["etsy"]["ready"] is True

    # PRINT_GUIDE.txt generated in English in both file_3d/ and etsy_pack/.
    guide = (out_dir / "file_3d" / "PRINT_GUIDE.txt").read_text(encoding="utf-8")
    assert "Sample Sculptural Bust (40 mm)" in guide
    assert "PRIVATE / PERSONAL USE ONLY" in guide
    assert "Hand-painted gold accents" in guide
    assert (out_dir / "etsy_pack" / "PRINT_GUIDE.txt").is_file()


def test_publish_pack_sensual_requires_censored_etsy_cover(tmp_path: Path):
    box = trimesh.creation.box(extents=[20.0, 20.0, 20.0])
    stl = tmp_path / "piece.stl"
    box.export(stl, file_type="stl")

    res = build_publish_pack(
        stl,
        tmp_path / "pack_sensual",
        slug="art-piece",
        content_rating="artistic_sensual",
        generate_renders=True,
        render_size="64,64",
    )
    assert res["ok"] is True
    manifest = json.loads(Path(res["manifest"]).read_text(encoding="utf-8"))
    renders = manifest["media"]["renders"]
    assert len(renders) == 6
    for rel in renders:
        assert (tmp_path / "pack_sensual" / rel).is_file()
    assert any(r.endswith("_front.png") for r in renders)
    assert any(r.endswith("_bottom.png") for r in renders)
    assert any(r.endswith("_hero_3_4.png") for r in renders)
    etsy = res["portal_readiness"]["etsy"]
    assert etsy["censored_cover_required"] is True
    assert etsy["ready"] is False
    assert any("censored" in b for b in etsy["blockers"])
