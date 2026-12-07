from pathlib import Path
import json
import os
import subprocess
import sys

import trimesh

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "u1"


def _run_cli(args: list[str], env_extra: dict[str, str]) -> tuple[int, dict]:
    env = os.environ.copy()
    env.update(env_extra)
    p = subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True, env=env, timeout=30)
    data = json.loads(p.stdout)
    return p.returncode, data


def test_cli_end_to_end_fdm_slicer_first_flow(tmp_path):
    prof_path = tmp_path / ".u1" / "profile.json"
    env = {"U1_PROFILE_PATH": str(prof_path)}

    # 1. Discover
    rc, disc = _run_cli(["discover"], env)
    assert rc == 0 and disc["ok"] is True
    assert disc["profile"]["configured"] is False

    # 2. Init custom FDM Slicer-First profile
    rc, init = _run_cli(
        [
            "init",
            "--preset",
            "fdm-generic",
            "--name",
            "Test Printer 220",
            "--bed",
            "220,220,220",
            "--nozzle",
            "0.4",
            "--slicer",
            "prusaslicer",
            "--no-dotenv",
        ],
        env,
    )
    assert rc == 0 and init["ok"] is True

    # 3. Profile show & set
    rc, shown = _run_cli(["profile", "show"], env)
    assert rc == 0 and shown["configured"] is True
    assert shown["profile"]["name"] == "Test Printer 220"

    # 4. DfAM check on STL
    stl = tmp_path / "box.stl"
    trimesh.creation.box(extents=(30, 20, 10)).export(stl)
    rc, dfam = _run_cli(["dfam", str(stl)], env)
    assert rc == 0 and dfam["ok"] is True
    assert dfam["printer"] == "Test Printer 220"
    assert dfam["min_wall_mm"] >= 9.9

    # 5. Handoff produces compliant 3MF + PrusaSlicer card
    out_dir = tmp_path / "model_job"
    rc, ho = _run_cli(["handoff", str(stl), "-d", str(out_dir), "--tool", "T0", "--material", "PLA", "--color", "#336699"], env)
    assert rc == 0 and ho["ok"] is True
    assert Path(ho["output"]).is_file()
    assert Path(ho["card"]).name == "APRI_IN_PRUSASLICER.md"

    # 6. Printer status in Slicer-First mode succeeds cleanly without network errors
    rc, st = _run_cli(["printer", "status"], env)
    assert rc == 0 and st["ok"] is True
    assert st["mode"] == "slicer-first"

    # 7. Check-gcode CLI works on valid file
    gcode = tmp_path / "sample.gcode"
    gcode.write_text(
        "; estimated printing time (normal mode) = 15m 0s\n"
        "; filament used [g] = 8.5\n"
        "; filament_type = PLA\n"
        "; layer_height = 0.20\n"
        "M109 S210\nM190 S60\nG90\nG1 X10 Y10 Z0.2 E1.0\n",
        encoding="utf-8",
    )
    rc, chk = _run_cli(["check-gcode", str(gcode)], env)
    assert rc == 0 and chk["ok"] is True
    assert "15 min" in chk["summary_it"]
