from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path

from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root, which_orca

# Real Orca CLI (OrcaSlicer 2.3/2.4). There is no --slice-all-plate flag.
# --slice 0 = all plates; --slice N = plate N (1-based in some builds, 0=all).


def slice_model(
    model: Path,
    *,
    out_dir: Path,
    machine: Path | None,
    process: Path | None,
    filament: Path | None,
    plate: str = "0",
    orient: bool = False,
    arrange: bool = False,
) -> dict:
    binary = which_orca()
    if binary is None:
        return {
            "ok": False,
            "tool": "u1-slice",
            "error": "Orca/Snapmaker Orca CLI not found",
            "hint": (
                "Slicing is Metodo B (opt-in). Default: open the 3MF in Snapmaker Orca. "
                "If you need CLI, install Snapmaker Orca and set ORCA_SLICER_BIN. "
                "Use flattened U1 profiles — inherited JSON silently falls back to defaults."
            ),
        }
    model = model.resolve()
    if not model.is_file():
        return {"ok": False, "tool": "u1-slice", "error": f"model not found: {model}"}
    out_dir.mkdir(parents=True, exist_ok=True)
    export_3mf = out_dir / f"{model.stem}.gcode.3mf"
    cmd = [str(binary), "--slice", plate, "--outputdir", str(out_dir), "--export-3mf", str(export_3mf)]
    settings: list[str] = []
    if machine:
        settings.append(str(machine.resolve()))
    if process:
        settings.append(str(process.resolve()))
    if settings:
        cmd.extend(["--load-settings", ";".join(settings)])
    if filament:
        cmd.extend(["--load-filaments", str(filament.resolve())])
    if orient:
        cmd.extend(["--orient", "1"])
    if arrange:
        cmd.extend(["--arrange", "1"])
    cmd.append(str(model))

    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return {"ok": False, "tool": "u1-slice", "error": "slice timeout (600s)", "cmd": cmd}

    ok = p.returncode == 0
    return {
        "ok": ok,
        "tool": "u1-slice",
        "cmd": cmd,
        "returncode": p.returncode,
        "output_dir": str(out_dir),
        "export_3mf": str(export_3mf) if export_3mf.exists() else None,
        "stdout": p.stdout[-8000:],
        "stderr": p.stderr[-8000:],
        "hint": (
            None
            if ok
            else (
                "Validate the G-code header: printer_settings_id must be a Snapmaker U1 profile, "
                "flavor Klipper, T ≤ 300 °C, ≤4 filaments, first Tn in T0–T3. "
                "Do not hand-write G-code if this fails."
            )
        ),
        "error": None if ok else (p.stderr or p.stdout or "slice failed")[-4000:],
    }


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    p = argparse.ArgumentParser(prog="u1 slice")
    p.add_argument("model", type=Path)
    p.add_argument("-d", "--out-dir", type=Path, required=True)
    p.add_argument("--machine", type=Path, default=os.environ.get("U1_ORCA_MACHINE") or None)
    p.add_argument("--process", type=Path, default=os.environ.get("U1_ORCA_PROCESS") or None)
    p.add_argument("--filament", type=Path, default=os.environ.get("U1_ORCA_FILAMENT") or None)
    p.add_argument("--plate", default="0", help="0 = all plates")
    p.add_argument("--orient", action="store_true")
    p.add_argument("--arrange", action="store_true")
    args = p.parse_args(argv)
    machine = Path(args.machine) if args.machine else None
    process = Path(args.process) if args.process else None
    filament = Path(args.filament) if args.filament else None
    return emit(
        slice_model(
            args.model,
            out_dir=args.out_dir,
            machine=machine,
            process=process,
            filament=filament,
            plate=args.plate,
            orient=args.orient,
            arrange=args.arrange,
        )
    )
