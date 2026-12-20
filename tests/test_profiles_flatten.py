from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from u1tools.profile import PrinterProfile  # noqa: E402
from u1tools.profiles_flatten import flatten_to_file, sync_profiles  # noqa: E402


def _write_json(path: Path, data: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def test_flatten_resolves_multi_level_inheritance(tmp_path):
    _write_json(
        tmp_path / "machine" / "fdm_machine_common.json",
        {"type": "machine", "name": "fdm_machine_common", "instantiation": "false", "gcode_flavor": "klipper", "max_temp": 260},
    )
    _write_json(
        tmp_path / "machine" / "u1_base.json",
        {"type": "machine", "name": "u1_base", "instantiation": "false", "inherits": "fdm_machine_common", "max_temp": 300, "extruders": 4},
    )
    leaf = _write_json(
        tmp_path / "machine" / "u1_04.json",
        {"type": "machine", "name": "Snapmaker U1 (0.4 nozzle)", "instantiation": "true", "inherits": "u1_base", "nozzle_diameter": ["0.4"]},
    )

    out = tmp_path / "flat" / "machine.json"
    res = flatten_to_file(leaf, out, [tmp_path])
    assert res["ok"] is True
    assert res["chain"] == ["fdm_machine_common", "u1_base", "Snapmaker U1 (0.4 nozzle)"]

    flat = json.loads(out.read_text(encoding="utf-8"))
    assert "inherits" not in flat
    assert flat["gcode_flavor"] == "klipper"
    assert flat["max_temp"] == 300
    assert flat["extruders"] == 4
    assert flat["nozzle_diameter"] == ["0.4"]


def test_flatten_detects_inheritance_cycle(tmp_path):
    a = _write_json(tmp_path / "a.json", {"type": "process", "name": "A", "inherits": "B"})
    _write_json(tmp_path / "b.json", {"type": "process", "name": "B", "inherits": "A"})
    res = flatten_to_file(a, tmp_path / "out.json", [tmp_path])
    assert res["ok"] is False
    assert "cycle" in res["error"].lower()


def test_flatten_guards_zero_filament_density(tmp_path):
    fil = _write_json(
        tmp_path / "bad_pla.json",
        {"type": "filament", "name": "Bad PLA", "instantiation": "true", "filament_density": ["0"]},
    )
    res_fail = flatten_to_file(fil, tmp_path / "fail.json", [tmp_path])
    assert res_fail["ok"] is False
    assert "filament_density=0" in res_fail["error"]

    res_fix = flatten_to_file(fil, tmp_path / "fixed.json", [tmp_path], fix_zero_density=True)
    assert res_fix["ok"] is True
    assert res_fix["warnings"]
    fixed = json.loads((tmp_path / "fixed.json").read_text(encoding="utf-8"))
    assert fixed["filament_density"] == ["1.24"]


def test_sync_profiles_matches_and_saves_flattened(tmp_path, monkeypatch):
    src = tmp_path / "vendor"
    _write_json(src / "machine" / "common.json", {"type": "machine", "name": "common_m", "instantiation": "false", "gcode_flavor": "klipper"})
    _write_json(src / "machine" / "u1.json", {"type": "machine", "name": "Snapmaker U1 (0.4 nozzle)", "instantiation": "true", "inherits": "common_m"})
    _write_json(src / "process" / "p.json", {"type": "process", "name": "0.20 Standard @Snapmaker U1", "instantiation": "true", "layer_height": "0.20"})
    _write_json(src / "filament" / "f.json", {"type": "filament", "name": "Snapmaker PLA", "instantiation": "true", "filament_density": ["1.24"]})

    prof_file = tmp_path / ".u1" / "profile.json"
    monkeypatch.setenv("U1_PROFILE_PATH", str(prof_file))
    prof = PrinterProfile()
    res = sync_profiles(root=tmp_path, profile=prof, source_dirs=[src], save_to_profile=True)
    assert res["ok"] is True
    assert Path(res["machine"]).is_file()
    assert Path(res["process"]).is_file()
    assert len(res["filaments"]) == 1 and Path(res["filaments"][0]).is_file()
    assert "inherits" not in json.loads(Path(res["machine"]).read_text(encoding="utf-8"))
    assert (tmp_path / "profiles" / "local" / "snapmaker-u1" / "manifest.json").is_file()


def test_sync_profiles_reads_utf8_bom_snapmaker_orca_profiles(tmp_path, monkeypatch):
    """Snapmaker Orca 2.4.2 ships official U1 JSON profiles with UTF-8 BOM."""
    src = tmp_path / "vendor"
    (src / "machine").mkdir(parents=True)
    (src / "process").mkdir(parents=True)
    (src / "filament").mkdir(parents=True)

    (src / "machine" / "u1.json").write_text(
        json.dumps({"type": "machine", "name": "Snapmaker U1 (0.4 nozzle)", "instantiation": "true", "nozzle_type": "stainless_steel"}),
        encoding="utf-8-sig",
    )
    # Distractor without BOM (e.g. another printer) must NOT beat the real BOM U1 profile.
    (src / "process" / "m1.json").write_text(
        json.dumps({"type": "process", "name": "0.20mm Standard @M1", "instantiation": "true", "layer_height": "0.20"}),
        encoding="utf-8",
    )
    (src / "process" / "u1_020.json").write_text(
        json.dumps({"type": "process", "name": "0.20mm Standard @Snapmaker U1 (0.4 nozzle)", "instantiation": "true", "layer_height": "0.20"}),
        encoding="utf-8-sig",
    )
    # Abrasive specialty PLA-CF (shorter name) must NOT beat standard PLA on default sync.
    (src / "filament" / "pla_cf.json").write_text(
        json.dumps({"type": "filament", "name": "Snapmaker PLA-CF @U1 0.4 nozzle", "instantiation": "true", "filament_density": ["1.24"]}),
        encoding="utf-8-sig",
    )
    (src / "filament" / "pla_u1.json").write_text(
        json.dumps({"type": "filament", "name": "Snapmaker PLA Basic @U1 0.4 nozzle", "instantiation": "true", "filament_density": ["1.24"]}),
        encoding="utf-8-sig",
    )

    monkeypatch.setenv("U1_PROFILE_PATH", str(tmp_path / ".u1" / "profile.json"))
    res = sync_profiles(root=tmp_path, profile=PrinterProfile(), source_dirs=[src], save_to_profile=False)
    assert res["ok"] is True
    proc = json.loads(Path(res["process"]).read_text(encoding="utf-8"))
    assert proc["name"] == "0.20mm Standard @Snapmaker U1 (0.4 nozzle)"
    fil = json.loads(Path(res["filaments"][0]).read_text(encoding="utf-8"))
    assert fil["name"] == "Snapmaker PLA Basic @U1 0.4 nozzle"
