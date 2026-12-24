from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess

from PIL import Image
import pytest
import trimesh

from u1tools import cli, doctor, packs, photo, routing, trellis
from u1tools.profile import load_preset


def _status():
    return {
        "tiers": {"core_llm_cad_loop": True, "mesh_edit": True, "ai3d_local": True,
                  "ai3d_local_multiview": False, "ai3d_cloud": True},
        "profile": {"configured": True, "autonomy_level": 0},
    }


def _call(capsys, *args, ok=True):
    code = cli.main(list(map(str, args)))
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is ok, data
    assert code == (0 if ok else 1)
    return data


def test_routes_default_local_and_shared_review_gate(monkeypatch, capsys):
    monkeypatch.setattr(routing, "collect", _status)
    for case, pack in [("cad", "cad"), ("organic", "ai3d-local"), ("photo", "ai3d-local"), ("mesh", "mesh-edit")]:
        result = _call(capsys, "route", case)
        assert Path(result["skill"]).is_file() and result["pack"] == pack
        assert result["level_0"][-4:] == ["preview", "dfam", "visual approval", "handoff"]
    blocked = _call(capsys, "route", "photo", "--views", 3)
    assert not blocked["ready"] and blocked["setup"].endswith(" --multiview")
    assert blocked["cloud_available"] and not blocked["automatic_fallback"]
    cloud = _call(capsys, "route", "photo", "--views", 4, "--engine", "fal-meshy")
    assert cloud["ready"] and cloud["paid_cloud"] and cloud["pack"] == "ai3d-cloud"
    assert "sculpture" in _call(capsys, "concept", "folded wings")["prompt"]


def test_nvidia_parsing_empty_timeout_and_multiple_gpus(monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda name: name)
    for code, output in [(124, ""), (0, "GPU, [N/A], 550"), (1, "bad, 42, driver")]:
        monkeypatch.setattr(doctor, "_run", lambda args: (code, output, ""))
        assert doctor.nvidia_info()["devices"] == []
    monkeypatch.setattr(doctor, "_run", lambda args: (0, '"GPU, A", 8192, 550\nRTX 3090, 24576, 550', ""))
    assert [g["vram_mib"] for g in doctor.nvidia_info()["devices"]] == [8192, 24576]


def test_doctor_is_offline_and_never_exposes_key(monkeypatch, tmp_path):
    monkeypatch.setenv("FAL_KEY", "never-echo-key")
    monkeypatch.setattr(doctor, "nvidia_info", lambda: {"devices": [{"vram_mib": 24576}]})
    monkeypatch.setattr(doctor, "_run", lambda cmd: (0, "v1", ""))
    monkeypatch.setattr(doctor, "which_openscad", lambda: None)
    monkeypatch.setattr(doctor, "_skill_status", lambda root: {})
    monkeypatch.setattr(trellis, "probe", lambda exe: {"ok": True, "multiview": False})
    monkeypatch.setattr(trellis, "missing_weights", lambda env: [])
    (tmp_path / "AGENTS.md").touch()
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "KNOWLEDGE.md").touch()
    py = packs.python_in(tmp_path / ".venv-ai3d")
    py.parent.mkdir(parents=True)
    py.touch()
    report = doctor.collect(tmp_path)
    assert report["tiers"]["mesh_edit"] and report["tiers"]["ai3d_local"] and report["tiers"]["ai3d_cloud"]
    assert not report["tiers"]["ai3d_local_multiview"]
    assert "never-echo-key" not in json.dumps(report)
    monkeypatch.setattr(trellis, "missing_weights", lambda env: ["dinov3"])
    assert not doctor.collect(tmp_path)["tiers"]["ai3d_local"]


def test_no_gpu_blocks_install_before_any_writes(tmp_path, monkeypatch):
    monkeypatch.setattr(doctor, "nvidia_info", lambda: {"devices": []})
    monkeypatch.setattr(packs.subprocess, "run", lambda *a, **k: pytest.fail("unexpected installation"))
    result = packs.setup(tmp_path, "ai3d-local")
    assert not result["ok"] and "NVIDIA" in result["error"]
    dry = packs.setup(tmp_path, "ai3d-local", dry_run=True)
    assert dry["ok"] and not dry["installed"] and dry["blockers"]
    assert "birefnet" in dry["weights"] and all("tex_" not in w for w in dry["weights"])
    assert not list(tmp_path.iterdir())


def test_setup_pack_targets_only_selected_venv(tmp_path, monkeypatch):
    monkeypatch.setattr(packs.shutil, "which", lambda _: "uv")
    ran = []
    monkeypatch.setattr(packs.subprocess, "run", lambda args, **kw: ran.append(args))
    for pack in packs.PACKS:
        if pack == "ai3d-local":
            continue
        ran.clear()
        result = packs.setup(tmp_path, pack)
        env = tmp_path / (".venv-ai3d" if pack == "ai3d-cloud" else ".venv")
        assert result["installed"] and ran[0][-1] == str(env)
        assert ran[1][4] == str(packs.python_in(env))
        assert ("rembg" in str(ran)) == (pack == "ai3d-cloud")
    with pytest.raises(ValueError):
        packs.plan(tmp_path, "mesh-edit", multiview=True)


def test_trellis_flags_and_version_probe(tmp_path, monkeypatch):
    exe = tmp_path / "mock.exe"
    exe.touch()
    for mv in ("", "--view PATH"):
        monkeypatch.setattr(trellis.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(
            [], 0, "", "--require-gpu --no-texture " + mv))
        info = trellis.probe(exe)
        assert info["ok"] and info["multiview"] is bool(mv)
    for count in (1, 3, 4):
        names = [name + ".png" for name in photo.VIEWS[:count]]
        cmd = trellis.command(exe, tmp_path, names, 1024, 42)
        assert "--no-texture" in cmd and "--require-gpu" in cmd
        assert cmd[1:3] == ["front.png", "raw.glb"]
        assert [cmd[i + 1] for i, flag in enumerate(cmd) if flag == "--view"] == [
            "right.png:90", "back.png:180", "left.png:270"][:count - 1]
    cmd_post = trellis.command(exe, tmp_path, ["front.png"], 512, 42, dump_post="raw.post")
    assert cmd_post[-4:] == ["--band", "1", "--dump-post", "raw.post"]


def test_trellis_post_to_glb_preserves_z_up_coordinates(tmp_path):
    import struct
    import numpy as np
    from u1tools.mesh import load_mesh

    box = trimesh.creation.box([0.2, 0.4, 0.8])
    post = tmp_path / "raw.post"
    glb = tmp_path / "raw.glb"
    verts = np.asarray(box.vertices, dtype="<f4")
    faces = np.asarray(box.faces, dtype="<i4")
    with post.open("wb") as stream:
        stream.write(struct.pack("<4i", len(verts), len(faces), 0, 512))
        stream.write(verts.tobytes())
        stream.write(faces.tobytes())
    info = trellis.post_to_glb(post, glb)
    assert info["vertices"] == len(verts) and info["faces"] == len(faces)
    reloaded = load_mesh(glb)
    assert reloaded.is_watertight
    assert np.allclose(reloaded.extents, [200.0, 400.0, 800.0], atol=1e-3)


def test_trellis_post_to_glb_separates_pinch_edges_for_stl(tmp_path):
    import struct
    import numpy as np
    from u1tools.mesh import process_photo

    # Two cubes sharing an edge (non-manifold 4-face pinch edge typical of Dual Contouring).
    a = trimesh.creation.box([0.2, 0.2, 0.2]).apply_translation([-0.1, -0.1, 0.0])
    b = trimesh.creation.box([0.2, 0.2, 0.2]).apply_translation([0.1, 0.1, 0.0])
    merged = trimesh.util.concatenate([a, b])
    merged.merge_vertices()
    assert not merged.is_watertight
    post = tmp_path / "pinch.post"
    glb = tmp_path / "pinch.glb"
    verts = np.asarray(merged.vertices, dtype="<f4")
    faces = np.asarray(merged.faces, dtype="<i4")
    with post.open("wb") as stream:
        stream.write(struct.pack("<4i", len(verts), len(faces), 0, 512))
        stream.write(verts.tobytes())
        stream.write(faces.tobytes())
    trellis.post_to_glb(post, glb)
    out = tmp_path / "pinch.stl"
    res = process_photo(glb, out, height_mm=50.0, cut_mm=0.6, keep_parts=True)
    assert res["ok"] and res["watertight"]


def test_download_hash_verification_and_cache(tmp_path, monkeypatch):
    import requests

    class Response:
        status_code = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def raise_for_status(self):
            pass

        def iter_content(self, size):
            yield b"weights"

    dest = tmp_path / "test.gguf"
    monkeypatch.setattr(requests, "get", lambda *a, **kw: Response())
    with pytest.raises(ValueError, match="SHA-256"):
        trellis.download("url", dest, 7, "0" * 64)
    assert not dest.exists()
    digest = hashlib.sha256(b"weights").hexdigest()
    trellis.download("url", dest, 7, digest)
    monkeypatch.setattr(requests, "get", lambda *a, **kw: pytest.fail("cache not reused"))
    trellis.download("url", dest, 7, digest)
    assert dest.read_bytes() == b"weights"


@pytest.fixture
def job(tmp_path, monkeypatch):
    monkeypatch.setattr(photo, "collect", lambda _: _status())
    monkeypatch.setattr(photo, "load_profile", lambda root: (load_preset("snapmaker-u1"), True, None))
    monkeypatch.setattr(photo, "_generate", lambda *a: pytest.fail("generation should be blocked"))
    src = tmp_path / "front.png"
    Image.new("RGB", (32, 32), "red").save(src)
    return ["photo", src, "-d", tmp_path / "out", "--height-mm", 50]


def test_dry_run_approval_and_billing_guards(capsys, job):
    original = _call(capsys, *job, "--concept", "--dry-run")
    assert not job[3].exists()
    _call(capsys, *job, "--concept", ok=False)
    Image.new("RGB", (32, 32), "blue").save(job[1])
    _call(capsys, *job, "--concept", "--approved-sha256", original["approval_sha256"], ok=False)
    _call(capsys, *job, "--engine", "fal-meshy", ok=False)
    _call(capsys, *job, "--allow-paid-cloud", ok=False)
    _call(capsys, *job, "--height-mm", "nan", ok=False)
    _call(capsys, *job, "--height-mm", 300, ok=False)
    _call(capsys, *job, "--cut-mm", 0, ok=False)
    _call(capsys, *job[:2], job[1], *job[2:], ok=False)
    assert not job[3].exists()


def test_photo_to_preview_dfam_and_manual_handoff(capsys, job, monkeypatch):
    def generate(args, root, folder, names):
        assert names == ["front.png"]
        assert (folder / names[0]).exists()
        trimesh.creation.icosphere(subdivisions=3).export(folder / "raw.glb")

    monkeypatch.setattr(photo, "_generate", generate)
    approved = _call(capsys, *job, "--dry-run")["approval_sha256"]
    result = _call(capsys, *job, "--concept", "--approved-sha256", approved)
    out = job[3]
    assert result["review_required"] and len(result["preview"]["images"]) == 7
    assert all(Path(path).is_file() for path in result["preview"]["images"].values())
    assert result["dfam"]["extents_mm"][2] == 50 and result["dfam"]["bed_contact_area_mm2"] > 16
    assert not (out / "part.3mf").exists() and (out / "ai3d" / "raw.glb").exists()
    _call(capsys, *job, ok=False)
    _call(capsys, "handoff", out / "part.stl", "-d", out)
    assert (out / "part.3mf").is_file()


def test_kept_detail_gets_its_own_wall_check(tmp_path, monkeypatch):
    from u1tools import preview

    raw = tmp_path / "source.glb"
    body = trimesh.creation.box([0.025, 0.05, 0.03])
    wing = trimesh.creation.box([0.005, 0.005, 0.0003]).apply_translation([0.025, 0, 0])
    trimesh.Scene([body, wing]).export(raw)
    monkeypatch.setattr(preview, "render_views", lambda *args: {"ok": True})
    result = photo.process(raw, tmp_path, 49.4, 0.6, True, load_preset("snapmaker-u1"))
    assert not result["ok"] and len(result["parts"]["objects"]) == 2
    assert result["dfam"]["bodies"][1]["min_wall_mm"] == pytest.approx(0.3)
    assert any(issue["code"] == "thin_wall" for issue in result["dfam"]["issues"])


def test_legacy_driver_blocks_prebuilt_only(tmp_path, monkeypatch):
    monkeypatch.delenv("U1_TRELLIS_BIN", raising=False)
    monkeypatch.setattr(doctor, "nvidia_info", lambda: {"devices": [{"driver": "572.1"}]})
    monkeypatch.setattr(packs.shutil, "which", lambda name: name)
    monkeypatch.setattr(packs.platform, "machine", lambda: "AMD64")
    monkeypatch.setattr(packs.sys, "platform", "win32")
    assert "580" in packs.plan(tmp_path, "ai3d-local")["blockers"][0]
    assert not packs.plan(tmp_path, "ai3d-local", multiview=True)["blockers"]
    assert "cuda12" not in trellis.ARCHIVES["win32"][0]


def test_route_cad_missing_surfaces_openscad_and_build123d_with_confirmation(monkeypatch, capsys):
    st = {
        "tiers": {"core": True, "core_llm_cad_loop": False, "mesh_edit": True,
                  "ai3d_local": False, "ai3d_local_multiview": False, "ai3d_cloud": False, "slicing": False},
        "profile": {"configured": True, "id": "snapmaker-u1", "autonomy_level": 0},
    }
    monkeypatch.setattr(routing, "collect", lambda: st)
    res = _call(capsys, "route", "cad")
    assert res["ready"] is False
    assert res["confirmation_required_before_install"] is True
    ids = {a["id"]: a for a in res["missing_actions"]}
    assert "openscad" in ids and ids["openscad"]["blocking"] is True
    assert "pack_cad" in ids and ids["pack_cad"]["dry_run_command"] == "python scripts/u1 setup-pack cad --dry-run"
    assert all(a["requires_confirmation"] for a in res["missing_actions"])


def test_route_photo_and_cloud_missing_actions(monkeypatch, capsys):
    st = {
        "tiers": {"core": True, "core_llm_cad_loop": False, "mesh_edit": True,
                  "ai3d_local": False, "ai3d_local_multiview": False, "ai3d_cloud": False, "slicing": False},
        "ai3d": {
            "local": {"max_vram_mib": 0, "driver_too_old_for_prebuilt": False},
            "cloud": {"packages": False, "key_configured": False},
        },
        "profile": {"configured": True, "id": "snapmaker-u1", "autonomy_level": 0},
    }
    monkeypatch.setattr(routing, "collect", lambda: st)
    local = _call(capsys, "route", "photo")
    assert local["ready"] is False and local["confirmation_required_before_install"] is True
    act = local["missing_actions"][0]
    assert act["id"] == "pack_ai3d_local"
    assert "NVIDIA GPU" in act["reason"]
    assert "11.1 GB" in act["approx_download"]
    assert act["dry_run_command"] == "python scripts/u1 setup-pack ai3d-local --dry-run"

    mv = _call(capsys, "route", "photo", "--views", 3)
    assert mv["ready"] is False
    assert mv["missing_actions"][0]["id"] == "pack_ai3d_local_multiview"
    assert "--multiview --dry-run" in mv["missing_actions"][0]["dry_run_command"]

    cloud = _call(capsys, "route", "photo", "--engine", "fal-meshy")
    assert cloud["ready"] is False
    cloud_ids = {a["id"] for a in cloud["missing_actions"]}
    assert cloud_ids == {"pack_ai3d_cloud", "fal_key"}


def test_route_need_slice_distinguishes_missing_slicer_vs_profiles(monkeypatch, capsys):
    base = {
        "tiers": {"core": True, "core_llm_cad_loop": True, "mesh_edit": True,
                  "ai3d_local": True, "ai3d_local_multiview": False, "ai3d_cloud": False, "slicing": False},
        "slicer": None,
        "profile": {"configured": True, "id": "snapmaker-u1", "autonomy_level": 0},
    }
    monkeypatch.setattr(routing, "collect", lambda: base)
    no_slicer = _call(capsys, "route", "photo", "--need-slice")
    assert no_slicer["ready"] is False and no_slicer["need_slice"] is True
    assert no_slicer["missing_actions"][0]["id"] == "slicer"
    assert "--skip-openscad --skip-vscode --install-slicer snapmaker-orca" in no_slicer["missing_actions"][0]["command"]

    # Non-Snapmaker printer prefers OrcaSlicer
    base["profile"]["id"] = "voron-24-300"
    voron = _call(capsys, "route", "photo", "--need-slice")
    assert "--install-slicer orcaslicer" in voron["missing_actions"][0]["command"]

    # CLI slicer installed, only flattened profiles missing
    base["slicer"] = {"type": "snapmaker-orca", "cli_slice_capable": True}
    no_prof = _call(capsys, "route", "photo", "--need-slice")
    assert no_prof["ready"] is False
    assert no_prof["missing_actions"][0]["id"] == "slicer_profiles"
    assert no_prof["missing_actions"][0]["command"] == "python scripts/u1 profiles sync"

    # Everything ready
    base["tiers"]["slicing"] = True
    ok = _call(capsys, "route", "photo", "--need-slice")
    assert ok["ready"] is True and ok["missing_actions"] == []
    assert ok["confirmation_required_before_install"] is False


def test_route_unconfigured_profile_and_optional_voxel_hint(monkeypatch, capsys):
    st = {
        "tiers": {"core": True, "core_llm_cad_loop": True, "mesh_edit": True, "mesh_voxel": False,
                  "ai3d_local": False, "ai3d_local_multiview": False, "ai3d_cloud": False, "slicing": False},
        "profile": {"configured": False, "id": "snapmaker-u1", "autonomy_level": 0},
    }
    monkeypatch.setattr(routing, "collect", lambda: st)
    res = _call(capsys, "route", "mesh")
    assert res["ready"] is True
    by_id = {a["id"]: a for a in res["missing_actions"]}
    assert set(by_id) == {"pack_mesh_voxel", "printer_profile"}
    assert by_id["pack_mesh_voxel"]["blocking"] is False and by_id["pack_mesh_voxel"]["requires_confirmation"] is True
    assert by_id["printer_profile"]["blocking"] is False and by_id["printer_profile"]["requires_confirmation"] is False


def test_trellis_pixal3d_and_direct3d_commands_and_y_up_post(tmp_path):
    import struct
    import numpy as np
    from u1tools.mesh import load_mesh

    exe = tmp_path / "trellis-cli.exe"
    exe.touch()
    pix_cmd = trellis.command(exe, tmp_path, ["front.png"], 1536, 42,
                              model="pixal3d", fov=30.0, dump_bg=True, dump_post="raw.post")
    assert "--model" in pix_cmd and pix_cmd[pix_cmd.index("--model") + 1] == "pixal3d"
    assert "--fov" in pix_cmd and pix_cmd[pix_cmd.index("--fov") + 1] == "30"
    assert "--dump-bg" in pix_cmd
    assert pix_cmd[-4:] == ["--band", "1", "--dump-post", "raw.post"]

    with pytest.raises(ValueError, match="single-view"):
        trellis.command(exe, tmp_path, ["front.png", "right.png"], 1024, 42, model="pixal3d")

    d3d_cmd = trellis.command(exe, tmp_path, ["front.png"], 1024, 42,
                              model="direct3d", d3d_steps=14, d3d_cfg=5.0)
    assert "--model" in d3d_cmd and d3d_cmd[d3d_cmd.index("--model") + 1] == "direct3d"
    assert d3d_cmd[d3d_cmd.index("--d3d-max-tokens") + 1] == str(trellis.D3D_MAX_TOKENS_SAFE)
    assert "--dump-post" not in d3d_cmd

    with pytest.raises(ValueError, match="gridDim"):
        trellis.command(exe, tmp_path, ["front.png"], 1024, 42, model="direct3d", d3d_max_tokens=75000)

    # Pixal3D .post is already glTF Y-up (height along Y=0.8 m). y_up=True must keep height on Z after load_mesh.
    box_yup = trimesh.creation.box([0.2, 0.8, 0.4])
    post, glb = tmp_path / "pixal.post", tmp_path / "pixal.glb"
    with post.open("wb") as stream:
        stream.write(struct.pack("<4i", len(box_yup.vertices), len(box_yup.faces), 0, 1024))
        stream.write(np.asarray(box_yup.vertices, dtype="<f4").tobytes())
        stream.write(np.asarray(box_yup.faces, dtype="<i4").tobytes())
    info = trellis.post_to_glb(post, glb, y_up=True)
    assert info["y_up"] is True
    reloaded = load_mesh(glb)
    assert reloaded.is_watertight
    assert np.allclose(reloaded.extents, [200.0, 400.0, 800.0], atol=1e-3)


def test_route_pixal3d_and_direct3d_engines(monkeypatch, capsys):
    st = {
        "tiers": {"core": True, "core_llm_cad_loop": True, "mesh_edit": True,
                  "ai3d_local": True, "ai3d_local_multiview": True,
                  "ai3d_local_pixal3d": True, "ai3d_local_direct3d": False,
                  "ai3d_cloud": False, "slicing": False},
        "profile": {"configured": True, "id": "snapmaker-u1", "autonomy_level": 0},
    }
    monkeypatch.setattr(routing, "collect", lambda: st)
    ok_pix = _call(capsys, "route", "photo", "--engine", "pixal3d")
    assert ok_pix["ready"] is True and ok_pix["required_tier"] == "ai3d_local_pixal3d"

    mv_pix = _call(capsys, "route", "photo", "--engine", "pixal3d", "--views", 3)
    assert mv_pix["ready"] is False and mv_pix["missing_actions"][0]["id"] == "pixal3d_single_view"

    miss_d3d = _call(capsys, "route", "photo", "--engine", "direct3d")
    assert miss_d3d["ready"] is False and miss_d3d["missing_actions"][0]["id"] == "direct3d_weights"


def test_photo_normalizes_dump_bg_cutouts_and_fov_help(tmp_path, capsys, job, monkeypatch):
    # Verify multi-cutout normalization preserves all files without clobbering existing targets.
    d = tmp_path / "cutout_dir"
    d.mkdir()
    (d / "raw_cutout.png").write_bytes(b"front")
    (d / "raw_cutout_1.png").write_bytes(b"side1")
    (d / "cutout_2.png").write_bytes(b"existing")
    (d / "raw_cutout_2.png").write_bytes(b"do_not_clobber")
    found = photo._normalize_cutouts(d)
    names = [Path(p).name for p in found]
    assert names == ["cutout.png", "cutout_1.png", "cutout_2.png", "raw_cutout_2.png"]
    assert (d / "cutout.png").read_bytes() == b"front"
    assert (d / "cutout_1.png").read_bytes() == b"side1"
    assert (d / "cutout_2.png").read_bytes() == b"existing"
    assert (d / "raw_cutout_2.png").read_bytes() == b"do_not_clobber"

    # End-to-end u1 photo exposes ai3d/cutout.png when --dump-bg writes raw_cutout.png.
    def generate(args, root, folder, names_in):
        Image.new("RGBA", (32, 32), (255, 0, 0, 255)).save(folder / "raw_cutout.png")
        trimesh.creation.icosphere(subdivisions=2).export(folder / "raw.glb")
        photo._normalize_cutouts(folder)

    monkeypatch.setattr(photo, "_generate", generate)
    res = _call(capsys, *job, "--dump-bg")
    out = job[3]
    assert Path(res["cutout"]) == out / "ai3d" / "cutout.png"
    assert (out / "ai3d" / "cutout.png").is_file()
    assert not (out / "ai3d" / "raw_cutout.png").exists()

    # --fov help must document horizontal FoV (matching trellis-cli --help).
    with pytest.raises(SystemExit) as exc:
        photo.main(["--help"])
    assert exc.value.code == 0
    help_out = capsys.readouterr().out
    assert "horizontal FoV" in help_out
    assert "vertical FoV" not in help_out


def test_rodin_mcp_probe_and_route(tmp_path, monkeypatch, capsys):
    # 1. Probe offline without hyper3d CLI or MCP config -> configured=False
    empty_cfg = tmp_path / "mcp_empty.json"
    empty_cfg.write_text(json.dumps({"mcpServers": {"other": {"serverUrl": "https://example.com"}}}), encoding="utf-8")
    monkeypatch.setenv("U1_MCP_CONFIG_PATH", str(empty_cfg))
    monkeypatch.setattr(doctor.shutil, "which", lambda _name: None)
    probe_none = doctor._probe_rodin_mcp()
    assert probe_none["configured"] is False
    assert probe_none["mcp_configured"] is False
    assert probe_none["endpoint"] == "https://api.hyper3d.com/api/mcp"

    # 2. Probe with Hyper3D MCP config (must never leak unrelated secret tokens)
    rodin_cfg = tmp_path / "mcp_rodin.json"
    rodin_cfg.write_text(
        json.dumps({
            "mcpServers": {
                "hyper3d": {
                    "serverUrl": "https://api.hyper3d.com/api/mcp",
                    "headers": {"Authorization": "Bearer super-secret-never-echo"},
                }
            }
        }),
        encoding="utf-8",
    )
    monkeypatch.setenv("U1_MCP_CONFIG_PATH", str(rodin_cfg))
    probe_ok = doctor._probe_rodin_mcp()
    assert probe_ok["configured"] is True
    assert probe_ok["mcp_configured"] is True
    assert "super-secret-never-echo" not in json.dumps(probe_ok)

    # 3. Route photo/organic with --engine rodin-mcp when missing vs configured
    st_missing = {
        "tiers": {"core": True, "core_llm_cad_loop": True, "mesh_edit": True,
                  "ai3d_local": False, "ai3d_rodin_mcp": False, "ai3d_cloud": False, "slicing": False},
        "profile": {"configured": True, "id": "snapmaker-u1", "autonomy_level": 0},
    }
    monkeypatch.setattr(routing, "collect", lambda: st_missing)
    r_miss = _call(capsys, "route", "organic", "--engine", "rodin-mcp")
    assert r_miss["ready"] is False
    assert r_miss["skill"] == "skills/rodin-mcp/SKILL.md"
    assert Path(r_miss["skill"]).is_file()
    assert r_miss["missing_actions"][0]["id"] == "rodin_mcp_setup"
    assert r_miss["paid_cloud"] is True

    st_ready = {
        **st_missing,
        "tiers": {**st_missing["tiers"], "ai3d_rodin_mcp": True},
    }
    monkeypatch.setattr(routing, "collect", lambda: st_ready)
    r_ok = _call(capsys, "route", "photo", "--engine", "rodin-mcp")
    assert r_ok["ready"] is True
    assert r_ok["rodin_mcp_available"] is True
    assert "detailed plan & consent" in r_ok["level_0"]

