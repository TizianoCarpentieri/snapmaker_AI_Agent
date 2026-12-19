import io
import json
import zipfile
from pathlib import Path

import numpy as np
import pytest
import trimesh

from u1tools import mesh
from u1tools.assemble import handoff
from u1tools.profile import load_preset


def _run(capsys, *args, ok=True):
    status = mesh.main(list(map(str, args)))
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] is ok, result
    assert status == (0 if ok else 1)
    return result


def test_3mf_inch_instances_and_obj_world_positions(tmp_path, capsys):
    box = trimesh.creation.box(extents=[2, 4, 8])
    scene = trimesh.Scene()
    scene.add_geometry(box, transform=trimesh.transformations.translation_matrix([9, 0, 0]))
    scene.add_geometry(box.copy(), transform=trimesh.transformations.translation_matrix([-9, 0, 0]))
    source = tmp_path / "assembly.3mf"
    # Trimesh exports a hardcoded millimetre unit, regardless of scene.units.
    with zipfile.ZipFile(io.BytesIO(scene.export(file_type="3mf"))) as package, \
            zipfile.ZipFile(source, "w") as fixture:
        for name in package.namelist():
            fixture.writestr(name, package.read(name).replace(b'unit="millimeter"', b'unit="inch"'))
    info = _run(capsys, "inspect", source)
    assert len(info["bodies"]) == 2
    assert info["extents_mm"] == pytest.approx([20 * 25.4, 4 * 25.4, 8 * 25.4])
    obj = tmp_path / "import.obj"
    box.apply_translation([10, 0, 0]).export(obj)
    assert _run(capsys, "inspect", obj)["bounds_mm"][0] == pytest.approx([9, -2, -4])


def test_repair_small_hole_and_scale_to_longest_axis(tmp_path, capsys):
    box = trimesh.creation.box(extents=[30, 20, 10])
    box.update_faces(np.arange(len(box.faces) - 1))
    src, out = tmp_path / "open.stl", tmp_path / "repaired.stl"
    box.export(src)
    assert not _run(capsys, "inspect", src)["watertight"]
    info = _run(capsys, "repair", src, "--max-mm", 60, "-o", out)
    assert info["watertight"]
    assert info["extents_mm"] == pytest.approx([60, 40, 20])
    assert info["volume_mm3"] == pytest.approx(48000)


def test_repair_keeps_watertight_mesh_with_sliver_triangle(tmp_path, capsys):
    # A watertight box where one face is subdivided with an almost-collinear sliver triangle.
    box = trimesh.creation.box(extents=[20, 20, 20])
    v = box.vertices.tolist()
    f = box.faces.tolist()
    i0, i1, i2 = f[0]
    mid = ((np.array(v[i0]) + np.array(v[i1])) / 2.0 + np.array([0.0, 0.0, 1e-12])).tolist()
    im = len(v)
    v.append(mid)
    f[0] = [i0, im, i2]
    f.append([im, i1, i2])
    # Also split the opposite neighbor sharing edge (i1, i0) to stay strictly watertight.
    for idx, tri in enumerate(f):
        if idx > 0 and i1 in tri and i0 in tri and i2 not in tri:
            other = [k for k in tri if k not in (i0, i1)][0]
            f[idx] = [i1, im, other]
            f.append([im, i0, other])
            break
    sliver = trimesh.Trimesh(v, f, process=False)
    assert sliver.is_watertight
    src, out = tmp_path / "sliver.stl", tmp_path / "clean.stl"
    sliver.export(src)
    info = _run(capsys, "repair", src, "--height-mm", 40, "-o", out)
    assert info["watertight"]


def test_cut_is_capped_and_not_just_translated(tmp_path, capsys):
    src = tmp_path / "box.stl"
    trimesh.creation.box([10, 10, 10]).apply_translation([0, 0, 17]).export(src)
    result = _run(capsys, "cut", src, "--cut-mm", 2, "-o", tmp_path / "cut.stl")
    assert result["bounds_mm"][0][2] == pytest.approx(0)
    assert result["volume_mm3"] == pytest.approx(800)
    assert result["watertight"]
    _run(capsys, "cut", src, "--cut-mm", 10, "-o", tmp_path / "erase.stl", ok=False)


def test_generated_glb_y_up_drop_floaters_or_keep_details(tmp_path):
    base = trimesh.creation.box([0.03, 0.02, 0.01])
    detail = trimesh.creation.box([0.003] * 3).apply_translation([0.04, 0, 0])
    src = tmp_path / "raw.glb"
    trimesh.Scene([base, detail]).export(src)
    result = mesh.process_photo(src, tmp_path / "clean.stl", height_mm=99, cut_mm=1, keep_parts=False)
    assert result["removed_bodies"] == 1
    assert result["extents_mm"] == pytest.approx([150, 50, 99])
    assert result["bounds_mm"][0][2] == pytest.approx(0)
    kept = mesh.process_photo(src, tmp_path / "full.stl", height_mm=99, cut_mm=1, keep_parts=True)
    assert kept["input_bodies"] == 2 and kept["removed_bodies"] == 0
    assert kept["extents_mm"][0] > 150


def test_cut_cannot_erase_an_entire_detail(tmp_path):
    src = tmp_path / "two.stl"
    part = trimesh.creation.box([10, 12, 20])
    detail = trimesh.creation.box([1, 1, 1]).apply_translation([8, 0, -9.5])
    trimesh.util.concatenate([part, detail]).export(src)
    with pytest.raises(ValueError, match="whole body"):
        mesh.process_photo(src, tmp_path / "result.stl", height_mm=18, cut_mm=2, keep_parts=True)


@pytest.mark.parametrize(("op", "volume"), [("union", 1500), ("intersection", 500), ("difference", 500)])
def test_manifold_booleans(tmp_path, capsys, op, volume):
    left, right, out = (tmp_path / f"{name}.stl" for name in ("left", "right", "out"))
    box = trimesh.creation.box([10] * 3)
    box.export(left)
    box.apply_translation([5, 0, 0]).export(right)
    info = _run(capsys, "boolean", left, right, "--op", op, "-o", out)
    assert info["volume_mm3"] == pytest.approx(volume)
    _run(capsys, "boolean", left, right, "--op", op, "-o", right, ok=False)


@pytest.mark.parametrize("inverted", [False, True])
def test_hollow_model_preserves_inner_wall(tmp_path, capsys, inverted):
    outer, inner = (trimesh.creation.icosphere(radius=r) for r in (10, 8))
    inner.invert()
    src = tmp_path / "hollow.stl"
    hollow = trimesh.util.concatenate([outer, inner])
    if inverted:
        hollow.invert()
    hollow.export(src)
    assert len(_run(capsys, "inspect", src)["bodies"]) == 1
    result = _run(capsys, "repair", src, "--largest", "-o", tmp_path / "shell.stl")
    assert result["volume_mm3"] == pytest.approx(outer.volume + inner.volume)


def test_nested_island_inside_hollow_shell_stays_separate(tmp_path, capsys):
    outer, inner, island = (trimesh.creation.box([size] * 3) for size in (20, 16, 5))
    inner.invert()
    src = tmp_path / "nested.stl"
    trimesh.util.concatenate([outer, island, inner]).export(src)
    info = _run(capsys, "inspect", src)
    assert [b["volume_mm3"] for b in info["bodies"]] == pytest.approx([20**3 - 16**3, 5**3])


def test_split_warns_on_overlapping_bodies(tmp_path, capsys):
    src = tmp_path / "overlap.3mf"
    large = trimesh.creation.box([10] * 3)
    detail = trimesh.creation.box([6] * 3).apply_translation([6, 0, 0])
    trimesh.Scene([large, detail]).export(src)
    result = _run(capsys, "split", src, "-d", tmp_path / "separate")
    assert result["overlapping_bodies"] == [[1, 2]]


def test_split_profile_and_handoff_preserve_alignment(tmp_path, capsys):
    root = Path(__file__).resolve().parents[1]
    source = tmp_path / "multi.stl"
    base = trimesh.creation.box([10, 20, 10])
    detail = trimesh.creation.box([4, 4, 4]).apply_translation([1, 2, 7])
    trimesh.util.concatenate([detail, base]).export(source)
    out = tmp_path / "split"
    args = ("split", source, "-d", out, "--tools", "T0,T1", "--profile")
    _run(capsys, *args, root / "printers" / "fdm_generic.json", ok=False)
    assert not out.exists()
    result = _run(capsys, *args, root / "printers" / "snapmaker_u1.json")
    assert result["objects"][1]["touchscreen"] == "Toolhead 2"
    assert not result["overlapping_bodies"]
    model = handoff(Path(result["toolmap"]), tmp_path / "job", profile=load_preset("snapmaker-u1"))
    assert model["ok"]
    assert [item["tool"] for item in model["objects"]] == ["T0", "T1"]
    assert mesh.load_mesh(Path(model["output"])).bounds[1, 2] == pytest.approx(9)


def test_invalid_parameters_and_source_overwrite(tmp_path, capsys):
    src, out = tmp_path / "box.stl", tmp_path / "out.stl"
    trimesh.creation.box([10] * 3).export(src)
    original = src.read_bytes()
    _run(capsys, "repair", src, "-o", src, ok=False)
    _run(capsys, "scale", src, "--height-mm", "nan", "-o", out, ok=False)
    _run(capsys, "voxel", src, "--pitch-mm", 0.00001, "-o", out, ok=False)
    assert not out.exists() and src.read_bytes() == original
    slender = tmp_path / "slender.stl"
    trimesh.creation.box([1000, 1, 1]).export(slender)
    error = _run(capsys, "voxel", slender, "--pitch-mm", 1, "-o", out, ok=False)
    assert "subdivision" in error["error"] and not out.exists()


def test_voxel_retains_pitch_and_world_origin(tmp_path, capsys):
    pytest.importorskip("skimage.measure")
    src, out = tmp_path / "box.stl", tmp_path / "voxel.stl"
    trimesh.creation.box([10, 4, 6]).apply_translation([15, 21, 33]).export(src)
    info = _run(capsys, "voxel", src, "--pitch-mm", 0.5, "-o", out)
    assert info["watertight"]
    assert info["extents_mm"] == pytest.approx([10, 4, 6], abs=0.51)
    assert np.mean(info["bounds_mm"], axis=0) == pytest.approx([15, 21, 33])


def test_solidify_hollow_open_bottom_shell_restores_solid_volume_and_flat_base(tmp_path, capsys):
    import manifold3d as md

    # Build a watertight open-bottom hollow vase shell (outer R=25, cavity R=22, H=60, open at Z=0).
    outer_m = trimesh.creation.cylinder(radius=25.0, height=60.0, sections=48).apply_translation([0, 0, 30.0])
    inner_m = trimesh.creation.cylinder(radius=22.0, height=58.0, sections=48).apply_translation([0, 0, 27.0])
    s_out = md.Manifold(md.Mesh(np.asarray(outer_m.vertices, dtype=np.float32), np.asarray(outer_m.faces, dtype=np.uint32)))
    s_in = md.Manifold(md.Mesh(np.asarray(inner_m.vertices, dtype=np.float32), np.asarray(inner_m.faces, dtype=np.uint32)))
    raw = (s_out - s_in).to_mesh()
    hollow = trimesh.Trimesh(raw.vert_properties[:, :3], raw.tri_verts, process=False)
    src, out = tmp_path / "hollow_vase.stl", tmp_path / "solid_vase.stl"
    hollow.export(src)

    info = _run(capsys, "solidify", src, "-o", out, "--grid-n", 96, "--erode-mm", 2.0, "--cut-mm", 0.4)
    assert info["watertight"] and info["solidified"]
    assert info["bounds_mm"][0][2] == pytest.approx(0.0, abs=1e-3)
    assert info["extents_mm"][2] == pytest.approx(60.0, abs=0.05)
    # Hollow shell volume is ~31 cm3; solidified cylinder volume should jump close to full ~117 cm3.
    assert info["volume_mm3"] > hollow.volume * 3.0
    assert info["volume_mm3"] == pytest.approx(outer_m.volume, rel=0.08)
