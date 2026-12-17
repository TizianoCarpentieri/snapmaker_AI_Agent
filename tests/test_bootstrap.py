from pathlib import Path
import importlib.util
import json
import sys

ROOT = Path(__file__).resolve().parents[1]


def _load_bootstrap():
    spec = importlib.util.spec_from_file_location("u1_bootstrap", ROOT / "scripts" / "bootstrap.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_upsert_env_fixes_commented_template_keys(tmp_path):
    bs = _load_bootstrap()
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    # Simulate fresh bootstrap writing OPENSCAD_PATH and SLICER_BIN onto commented template lines (Bug B1)
    updated = bs.upsert_env_text(example, "OPENSCAD_PATH", r"C:\Program Files\OpenSCAD\openscad.exe")
    updated = bs.upsert_env_text(updated, "ORCA_SLICER_BIN", "/Applications/Snapmaker Orca.app/Contents/MacOS/Snapmaker_Orca")

    lines = updated.splitlines()
    assert any(l == r'OPENSCAD_PATH="C:\Program Files\OpenSCAD\openscad.exe"' for l in lines)
    assert any(l == 'ORCA_SLICER_BIN="/Applications/Snapmaker Orca.app/Contents/MacOS/Snapmaker_Orca"' for l in lines)

    # Updating an already-active key replaces in place without duplicating
    updated2 = bs.upsert_env_text(updated, "OPENSCAD_PATH", "/usr/bin/openscad")
    active = [l for l in updated2.splitlines() if l.startswith("OPENSCAD_PATH=")]
    assert active == ["OPENSCAD_PATH=/usr/bin/openscad"]

    # Adding a brand-new key appends cleanly
    updated3 = bs.upsert_env_text(updated2, "CUSTOM_FLAG", "yes")
    assert "CUSTOM_FLAG=yes" in updated3.splitlines()


def test_find_openscad_discovers_nested_windows_zip(tmp_path, monkeypatch):
    bs = _load_bootstrap()
    monkeypatch.delenv("OPENSCAD_PATH", raising=False)
    monkeypatch.setattr(bs.shutil, "which", lambda _name: None)
    nested = tmp_path / "OpenSCAD" / "openscad-2026.05.01" / ("openscad.exe" if bs.os.name == "nt" else "OpenSCAD")
    nested.parent.mkdir(parents=True, exist_ok=True)
    nested.write_text("stub", encoding="utf-8")
    found = bs.find_openscad(apps=tmp_path)
    assert found == nested


def test_bootstrap_wrappers_invoke_uv_run_without_system_python():
    ps1 = (ROOT / "scripts" / "bootstrap.ps1").read_text(encoding="utf-8")
    sh = (ROOT / "scripts" / "bootstrap.sh").read_text(encoding="utf-8")
    assert "uv" in ps1 and "run --no-project --python 3.12" in ps1
    assert "Python is required" not in ps1
    assert "uv run --no-project --python 3.12" in sh
    assert "python3 is required" not in sh


def test_vscode_settings_is_cross_platform():
    cfg = json.loads((ROOT / ".vscode" / "settings.json").read_text(encoding="utf-8"))
    assert "python.defaultInterpreterPath" not in cfg
    assert cfg.get("python.terminal.activateEnvironment") is True


def test_bootstrap_supports_skip_openscad_flag():
    src = (ROOT / "scripts" / "bootstrap.py").read_text(encoding="utf-8")
    assert "--skip-openscad" in src
    assert "if not args.skip_openscad:" in src
