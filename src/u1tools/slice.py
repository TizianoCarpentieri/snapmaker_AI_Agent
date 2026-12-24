from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path
from typing import Any

from u1tools.gcode_check import extract_gcode_from_3mf, validate_gcode_file
from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root, which_slicer
from u1tools.profile import PrinterProfile, load_profile

# Real Orca / Snapmaker Orca / Bambu Studio CLI flags.
# --slice 0 = all plates; --load-settings "machine.json;process.json"; --load-filaments "f1.json;f2.json".


def _validate_flattened_profile(path: Path, label: str) -> str | None:
    if not path.is_file():
        return f"{label} profile not found: {path}"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return f"{label} profile is not valid JSON ({path}): {exc}"
    if not isinstance(data, dict):
        return f"{label} profile must be a JSON object: {path}"
    if "inherits" in data:
        return (
            f"{label} profile '{path.name}' still contains 'inherits' ({data['inherits']!r}). "
            "Orca CLI silently falls back to wrong defaults on inherited JSONs. "
            "Flatten it first with `python scripts/u1 profiles flatten` or `python scripts/u1 profiles sync`."
        )
    return None


def _split_filament_args(raw_filaments: list[str] | None) -> list[Path]:
    out: list[Path] = []
    if not raw_filaments:
        return out
    for item in raw_filaments:
        for part in str(item).split(";"):
            p = part.strip()
            if p:
                out.append(Path(p))
    return out


def _parse_set_override(raw: str) -> tuple[str, Any]:
    if "=" not in raw:
        raise ValueError(f"Invalid --set override {raw!r}: expected KEY=VALUE")
    key, val = raw.split("=", 1)
    key = key.strip()
    if not key or key == "inherits":
        raise ValueError(f"Forbidden or empty process override key: {key!r}")
    val_s = val.strip()
    if val_s.startswith(("[", "{")) or val_s in {"true", "false", "null"}:
        try:
            return key, json.loads(val_s)
        except json.JSONDecodeError:
            pass
    return key, val_s


def _coerce_override_value(base_val: Any, new_val: Any) -> Any:
    """Match Orca/Snapmaker Orca flattened JSON schema types (mostly str or 1-item list of str)."""
    if isinstance(base_val, list) and not isinstance(new_val, list):
        elem_type = type(base_val[0]) if base_val else str
        coerced = str(new_val) if elem_type is str else new_val
        return [coerced]
    if isinstance(base_val, str) and not isinstance(new_val, (str, list, dict)):
        return str(new_val)
    return new_val


def _write_process_override(base_process: Path, overrides: dict[str, Any], out_dir: Path) -> tuple[Path, dict[str, Any]]:
    data = json.loads(base_process.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"process profile must be a JSON object: {base_process}")
    if "inherits" in data:
        raise ValueError(f"process profile '{base_process.name}' still contains 'inherits'.")
    applied: dict[str, Any] = {}
    for k, v in overrides.items():
        if k == "inherits":
            raise ValueError("Cannot inject 'inherits' via process overrides.")
        coerced = _coerce_override_value(data.get(k), v) if k in data else v
        data[k] = coerced
        applied[k] = coerced
    out_dir.mkdir(parents=True, exist_ok=True)
    override_path = out_dir / "_process_override.json"
    override_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return override_path, applied


def slice_model(
    model: Path,
    *,
    out_dir: Path,
    machine: Path | None = None,
    process: Path | None = None,
    filaments: list[Path] | None = None,
    filament: Path | None = None,
    process_overrides: dict[str, Any] | None = None,
    plate: str = "0",
    orient: bool = False,
    arrange: bool = False,
    profile: PrinterProfile | None = None,
    slicer_bin: Path | None = None,
    validate: bool = True,
) -> dict[str, Any]:
    if profile is None:
        profile, _, _ = load_profile()

    if slicer_bin is not None:
        binary = slicer_bin
        slicer_type = str(profile.slicer.get("type") or "orcaslicer")
    else:
        slicer_type, binary = which_slicer(
            preferred_type=profile.slicer.get("type"),
            configured_bin=profile.slicer.get("bin"),
            cli_only=True,
        )
    if binary is None:
        return {
            "ok": False,
            "tool": "u1-slice",
            "error": "CLI-capable slicer (Snapmaker Orca / OrcaSlicer / Bambu Studio) not found",
            "hint": (
                "Slicing CLI is opt-in (Level 1/2). Default Level 0: open the .3mf in your slicer GUI. "
                "To enable CLI slicing, install Snapmaker Orca or OrcaSlicer and run `python scripts/u1 profiles sync`."
            ),
        }

    model = model.resolve()
    if not model.is_file():
        return {"ok": False, "tool": "u1-slice", "error": f"model not found: {model}"}

    # Resolve defaults from profile / .env if omitted
    if machine is None:
        m_cfg = profile.slicer.get("machine_profile") or os.environ.get("U1_ORCA_MACHINE", "").strip()
        if m_cfg:
            machine = Path(m_cfg)
    if process is None:
        p_cfg = profile.slicer.get("process_profile") or os.environ.get("U1_ORCA_PROCESS", "").strip()
        if p_cfg:
            process = Path(p_cfg)

    fil_list: list[Path] = list(filaments or [])
    if filament is not None and filament not in fil_list:
        fil_list.append(filament)
    if not fil_list:
        cfg_fils = profile.slicer.get("filament_profiles") or []
        if cfg_fils:
            fil_list = [Path(f) for f in cfg_fils if str(f).strip()]
        else:
            env_f = os.environ.get("U1_ORCA_FILAMENT", "").strip()
            if env_f:
                fil_list = _split_filament_args([env_f])

    if len(fil_list) > profile.extruders:
        return {
            "ok": False,
            "tool": "u1-slice",
            "error": f"{len(fil_list)} filament profiles exceed {profile.name} extruder limit ({profile.extruders}).",
        }

    # Refuse non-flattened profiles before launching the slicer (Fix B9-1)
    profile_errors: list[str] = []
    if machine is not None:
        err = _validate_flattened_profile(machine.resolve(), "machine")
        if err:
            profile_errors.append(err)
    if process is not None:
        err = _validate_flattened_profile(process.resolve(), "process")
        if err:
            profile_errors.append(err)
    for idx, fpath in enumerate(fil_list):
        err = _validate_flattened_profile(fpath.resolve(), f"filament[{idx}]")
        if err:
            profile_errors.append(err)
    if profile_errors:
        return {
            "ok": False,
            "tool": "u1-slice",
            "error": " ; ".join(profile_errors),
            "profile_errors": profile_errors,
            "hint": "Run `python scripts/u1 profiles sync` to generate flattened JSON profiles automatically.",
        }

    out_dir.mkdir(parents=True, exist_ok=True)
    applied_overrides: dict[str, Any] = {}
    effective_process = process
    if process_overrides:
        if process is None:
            return {
                "ok": False,
                "tool": "u1-slice",
                "error": "process_overrides requires a base flattened process profile (run `u1 profiles sync` or pass --process).",
            }
        try:
            effective_process, applied_overrides = _write_process_override(process.resolve(), process_overrides, out_dir)
        except Exception as exc:
            return {"ok": False, "tool": "u1-slice", "error": f"Failed to apply process overrides: {exc}"}

    export_3mf = out_dir / f"{model.stem}.gcode.3mf"
    cmd = [str(binary), "--slice", plate, "--outputdir", str(out_dir), "--export-3mf", str(export_3mf)]

    settings: list[str] = []
    if machine:
        settings.append(str(machine.resolve()))
    if effective_process:
        settings.append(str(effective_process.resolve()))
    if settings:
        cmd.extend(["--load-settings", ";".join(settings)])
    if fil_list:
        cmd.extend(["--load-filaments", ";".join(str(f.resolve()) for f in fil_list)])
    if orient:
        cmd.extend(["--orient", "1"])
    if arrange:
        cmd.extend(["--arrange", "1"])
    cmd.append(str(model))

    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return {"ok": False, "tool": "u1-slice", "error": "slice timeout (600s)", "cmd": cmd}

    # Snapmaker Orca 2.4.2 CLI on Windows can crash (0xC0000005 / 3221225477) when --export-3mf
    # receives a path alongside --outputdir; retry cleanly without --export-3mf so it emits plate_1.gcode.
    if p.returncode != 0 and "--export-3mf" in cmd:
        idx_e = cmd.index("--export-3mf")
        cmd_retry = cmd[:idx_e] + cmd[idx_e + 2 :]
        try:
            p_retry = subprocess.run(cmd_retry, capture_output=True, text=True, timeout=600)
            if p_retry.returncode == 0:
                p = p_retry
                cmd = cmd_retry
        except subprocess.TimeoutExpired:
            pass

    if p.returncode != 0:
        return {
            "ok": False,
            "tool": "u1-slice",
            "slicer": slicer_type,
            "cmd": cmd,
            "returncode": p.returncode,
            "output_dir": str(out_dir),
            "export_3mf": str(export_3mf) if export_3mf.exists() else None,
            "stdout": p.stdout[-8000:],
            "stderr": p.stderr[-8000:],
            "error": (p.stderr or p.stdout or "slice failed")[-4000:],
            "hint": "Check flattened profiles or open the .3mf directly in the slicer GUI. Never hand-write G-code.",
        }

    # Verify sliced artifact actually exists and extract runnable .gcode (Fix B9-1 & B9-2)
    extracted_gcode: Path | None = None
    target_for_check: Path | None = None

    if export_3mf.is_file() and export_3mf.stat().st_size > 100:
        target_for_check = export_3mf
        out_gcode = out_dir / f"{model.stem}.gcode"
        try:
            text, _ = extract_gcode_from_3mf(export_3mf, out_gcode=out_gcode)
            if text:
                extracted_gcode = out_gcode
        except Exception:
            extracted_gcode = None
    else:
        direct_gcodes = sorted(out_dir.glob("*.gcode"))
        if direct_gcodes and direct_gcodes[0].stat().st_size > 20:
            extracted_gcode = direct_gcodes[0]
            target_for_check = extracted_gcode

    if target_for_check is None:
        return {
            "ok": False,
            "tool": "u1-slice",
            "slicer": slicer_type,
            "cmd": cmd,
            "returncode": p.returncode,
            "output_dir": str(out_dir),
            "export_3mf": None,
            "gcode": None,
            "stdout": p.stdout[-8000:],
            "stderr": p.stderr[-8000:],
            "error": "Slicer exited 0 but produced no .gcode.3mf or .gcode output.",
        }

    validation: dict[str, Any] | None = None
    if validate:
        validation = validate_gcode_file(extracted_gcode or target_for_check, profile=profile)
        ok = bool(validation.get("ok"))
    else:
        ok = True

    summary_it = validation.get("summary_it") if validation else None
    meta = (validation or {}).get("metadata") or {}
    return {
        "ok": ok,
        "tool": "u1-slice",
        "slicer": slicer_type,
        "printer": profile.name,
        "cmd": cmd,
        "returncode": p.returncode,
        "output_dir": str(out_dir),
        "export_3mf": str(export_3mf) if export_3mf.is_file() else None,
        "gcode": str(extracted_gcode) if extracted_gcode and extracted_gcode.is_file() else None,
        **({"process_overrides": applied_overrides} if applied_overrides else {}),
        "summary_it": summary_it,
        "estimated_time_str": meta.get("estimated_time_str"),
        "filament_used_g": meta.get("filament_used_g"),
        "validation": validation,
        "stdout": p.stdout[-4000:],
        "stderr": p.stderr[-4000:],
        "error": None if ok else "G-code safety validation failed (see validation.issues). Do not upload or print.",
        "hint": (
            f"Slice verified: {summary_it}. Ready for `u1 printer upload` (Level 1/2)."
            if ok
            else "Fix the profile/model and re-slice, or open part.3mf in the slicer GUI. Never edit G-code by hand."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    p = argparse.ArgumentParser(prog="u1 slice")
    p.add_argument("model", type=Path)
    p.add_argument("-d", "--out-dir", type=Path, required=True)
    p.add_argument("--machine", type=Path, default=None)
    p.add_argument("--process", type=Path, default=None)
    p.add_argument(
        "--filament",
        action="append",
        default=[],
        help="flattened filament JSON (repeatable or ;-separated for multi-color jobs)",
    )
    p.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="override a flattened process profile key for this slice only (repeatable, e.g. --set layer_height=0.16)",
    )
    p.add_argument(
        "--process-overrides",
        type=Path,
        default=None,
        help="optional JSON file of process key overrides merged onto the flattened base process profile",
    )
    p.add_argument("--plate", default="0", help="0 = all plates")
    p.add_argument("--orient", action="store_true")
    p.add_argument("--arrange", action="store_true")
    p.add_argument("--profile", type=Path, default=None, help="explicit printer profile JSON path")
    args = p.parse_args(argv)
    profile, _, _ = load_profile(explicit_path=args.profile)
    fils = _split_filament_args(args.filament)
    overrides: dict[str, Any] = {}
    try:
        if args.process_overrides is not None:
            raw_ov = json.loads(args.process_overrides.read_text(encoding="utf-8-sig"))
            if not isinstance(raw_ov, dict):
                raise ValueError("--process-overrides must contain a JSON object")
            overrides.update(raw_ov)
        for item in args.set:
            k, v = _parse_set_override(item)
            overrides[k] = v
    except Exception as exc:
        return emit({"ok": False, "tool": "u1-slice", "error": str(exc)})
    return emit(
        slice_model(
            args.model,
            out_dir=args.out_dir,
            machine=args.machine,
            process=args.process,
            filaments=fils or None,
            process_overrides=overrides or None,
            plate=args.plate,
            orient=args.orient,
            arrange=args.arrange,
            profile=profile,
        )
    )
