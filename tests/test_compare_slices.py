import json
import zipfile
from pathlib import Path

from test_gcode_and_slice import VALID_U1_GCODE
from u1tools.compare_slices import main


def _slice(tmp_path, name, minutes, grams):
    path = tmp_path / name
    data = VALID_U1_GCODE.replace("48m 12s", f"{minutes}m").replace("22.4, 0.0", str(grams))
    if path.suffix == ".3mf":
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("Metadata/plate_1.gcode", data)
    else:
        path.write_text(data, encoding="utf-8")
    return path


def _compare(capsys, *candidates, approvals=(), expected=0):
    preset = Path(__file__).resolve().parents[1] / "printers" / "snapmaker_u1.json"
    args = [str(file) for file in candidates] + ["--profile", str(preset)]
    for path in approvals:
        args.extend(["--approved", str(path)])
    assert main(args) == expected
    return json.loads(capsys.readouterr().out)


def test_compare_requires_visual_approval_and_never_writes(tmp_path, capsys):
    rich = _slice(tmp_path, "rich.gcode", 70, 32)
    light = _slice(tmp_path, "light.gcode.3mf", 60, 25.5)
    flawed = _slice(tmp_path, "flawed.gcode", 28, 12)
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    assert _compare(capsys, rich, light, flawed)["recommendation"] is None
    result = _compare(capsys, rich, light, flawed, approvals=[rich, light])
    assert result["recommendation"] == str(light)
    assert result["frontier"] == [str(light)]
    assert result["candidates"][1]["estimated_time_seconds"] == 3600
    assert result["candidates"][1]["filament_used_g"] == 25.5
    assert result["candidates"][1]["delta_vs_first"] == {"seconds": -600, "grams": -6.5}
    assert result["candidates"][2]["excluded"] == ["quality_unapproved"]
    assert before == {p: p.read_bytes() for p in tmp_path.iterdir()}


def test_compare_exposes_ties_and_tradeoffs_without_weighting(tmp_path, capsys):
    quick = _slice(tmp_path, "quick.gcode", 25, 30)
    light = _slice(tmp_path, "light.gcode", 45, 28)
    tie = _slice(tmp_path, "tie.gcode", 45, 28)
    costly = _slice(tmp_path, "costly.gcode", 45, 39)
    files = [quick, light, tie, costly]
    result = _compare(capsys, *files, approvals=files)
    assert result["recommendation"] is None
    assert result["frontier"] == [str(quick), str(light), str(tie)]


def test_compare_rejects_bad_checks_unknown_metrics_and_multiplate(tmp_path, capsys):
    unsafe = _slice(tmp_path, "unsafe.gcode", 2, 1)
    unsafe.write_text(unsafe.read_text().replace("Snapmaker U1", "Other"), encoding="utf-8")
    incomplete = _slice(tmp_path, "unknown.gcode", 10, "nan")
    multi = _slice(tmp_path, "multi.gcode.3mf", 3, 5)
    with zipfile.ZipFile(multi, "a") as archive:
        archive.writestr("Metadata/plate_2.gcode", VALID_U1_GCODE)
    files = [unsafe, incomplete, multi]
    result = _compare(capsys, *files, approvals=files, expected=1)
    assert result["recommendation"] is None
    assert result["frontier"] == []
    assert result["candidates"][0]["issues"][0]["code"] == "printer_profile_mismatch"
    assert result["candidates"][1]["filament_used_g"] is None
    assert "single-plate" in result["candidates"][2]["error"]


def test_comparison_requires_distinct_inputs_and_matching_approvals(tmp_path, capsys):
    one = _slice(tmp_path, "one.gcode", 3, 2)
    two = _slice(tmp_path, "two.gcode", 6, 3)
    assert not _compare(capsys, one, one, expected=1)["ok"]
    assert not _compare(capsys, one, two, approvals=[tmp_path / "typo.gcode"], expected=1)["ok"]
