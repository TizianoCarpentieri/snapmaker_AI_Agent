from pathlib import Path
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from u1tools.discover import discover, init_profile  # noqa: E402
from u1tools.doctor import collect  # noqa: E402
from u1tools.profile import list_presets, load_preset, load_profile  # noqa: E402


def test_all_builtin_presets_are_valid():
    presets = list_presets(ROOT)
    ids = {p["id"] for p in presets}
    assert {"snapmaker-u1", "klipper-generic", "fdm-generic"}.issubset(ids)
    for item in presets:
        prof = load_preset(item["id"], ROOT)
        assert len(prof.bed_mm) == 3
        assert prof.nozzle_mm > 0
        assert prof.extruders >= 1


def test_discover_and_init_quick_and_guided(tmp_path, monkeypatch):
    prof_file = tmp_path / ".u1" / "profile.json"
    monkeypatch.setenv("U1_PROFILE_PATH", str(prof_file))

    disc = discover(root=ROOT)
    assert disc["ok"] is True
    assert disc["profile"]["configured"] is False
    assert len(disc["quick_options"]) == 3

    # Guided init for a generic Klipper printer
    res = init_profile(
        root=ROOT,
        preset="klipper-generic",
        name="Voron Custom",
        bed="300,300,280",
        extruders=1,
        nozzle=0.6,
        backend="moonraker-generic",
        host="192.168.1.99",
        port=7125,
        autonomy=1,
        write_dotenv=False,
    )
    assert res["ok"] is True
    assert prof_file.is_file()

    loaded, configured, _ = load_profile(ROOT)
    assert configured is True
    assert loaded.name == "Voron Custom"
    assert loaded.bed_mm == [300.0, 300.0, 280.0]
    assert loaded.nozzle_mm == 0.6
    assert loaded.min_wall_mm == 1.2
    assert loaded.autonomy_level == 1
    assert loaded.backend["type"] == "moonraker-generic"

    # Refuses autonomy >= 1 with backend 'none'
    bad = init_profile(
        root=ROOT,
        preset="fdm-generic",
        backend="none",
        autonomy=1,
        write_dotenv=False,
    )
    assert bad["ok"] is False


def test_doctor_handles_empty_port_and_accurate_slicing_tier(tmp_path, monkeypatch):
    # Bug B8: empty port string in .env must NOT crash doctor with ValueError
    prof_file = tmp_path / ".u1" / "profile.json"
    monkeypatch.setenv("U1_PROFILE_PATH", str(prof_file))
    monkeypatch.setenv("SNAPMAKER_U1_PORT", "")
    monkeypatch.setenv("PRINTER_PORT", "")
    # Set empty strings instead of deleting so load_dotenv(ROOT) does not reload a developer's local .env.
    monkeypatch.setenv("U1_ORCA_MACHINE", "")
    monkeypatch.setenv("U1_ORCA_PROCESS", "")
    monkeypatch.setenv("U1_ORCA_FILAMENT", "")

    # Even if a fake slicer binary exists, tiers.slicing MUST be False without flattened profiles!
    fake_slicer = tmp_path / "orca-slicer.exe"
    fake_slicer.write_text("stub", encoding="utf-8")
    monkeypatch.setenv("ORCA_SLICER_BIN", str(fake_slicer))

    rep = collect(ROOT)
    assert rep["printer"]["port"] == 7125
    assert rep["tiers"]["slicer_gui"] is True
    assert rep["tiers"]["slicing"] is False
    if os.name == "nt":
        assert not any("brew install" in e for e in rep["errors"])
