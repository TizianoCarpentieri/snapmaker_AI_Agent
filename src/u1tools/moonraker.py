from __future__ import annotations

import argparse
import os
from pathlib import Path

from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root

STATUS_OBJECTS = (
    "print_stats",
    "virtual_sdcard",
    "toolhead",
    "extruder",
    "extruder1",
    "extruder2",
    "extruder3",
    "heater_bed",
    "print_task_config",
    "filament_detect",
)


def _base() -> tuple[str, dict[str, str]]:
    host = os.environ.get("SNAPMAKER_U1_HOST", "").strip()
    if not host:
        raise RuntimeError("SNAPMAKER_U1_HOST is not set")
    port = os.environ.get("SNAPMAKER_U1_PORT", "7125").strip() or "7125"
    headers = {}
    key = os.environ.get("SNAPMAKER_U1_API_KEY", "").strip()
    if key:
        headers["X-Api-Key"] = key
    return f"http://{host}:{port}", headers


def status() -> dict:
    try:
        import requests
    except ImportError:
        return {"ok": False, "tool": "u1-status", "error": "requests not installed"}
    try:
        base, headers = _base()
    except RuntimeError as e:
        return {"ok": False, "tool": "u1-status", "error": str(e)}
    q = "&".join(STATUS_OBJECTS)
    url = f"{base}/printer/objects/query?{q}"
    try:
        r = requests.get(url, headers=headers, timeout=8)
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        return {"ok": False, "tool": "u1-status", "error": f"moonraker query failed: {e}", "url": url}

    status = (data.get("result") or {}).get("status") or {}
    toolhead = status.get("toolhead") or {}
    stats = status.get("print_stats") or {}
    vsd = status.get("virtual_sdcard") or {}
    return {
        "ok": True,
        "tool": "u1-status",
        "url": url,
        "print_state": stats.get("state"),
        "filename": stats.get("filename"),
        "active_extruder": toolhead.get("extruder"),
        "virtual_sdcard_active": vsd.get("is_active"),
        "raw": status,
        "hint": (
            "Do not trust object `extruder` alone — it can be PARKED while extruder1 prints. "
            "T0=Toolhead 1=extruder … T3=Toolhead 4=extruder3."
        ),
    }


def upload(path: Path, *, print_started: bool = False) -> dict:
    try:
        import requests
    except ImportError:
        return {"ok": False, "tool": "u1-upload", "error": "requests not installed"}
    if print_started:
        return {
            "ok": False,
            "tool": "u1-upload",
            "error": "refusing print=true on upload",
            "hint": "Upload is always print=false. Start is a separate gated command.",
        }
    path = path.resolve()
    if not path.is_file():
        return {"ok": False, "tool": "u1-upload", "error": f"file not found: {path}"}
    try:
        base, headers = _base()
    except RuntimeError as e:
        return {"ok": False, "tool": "u1-upload", "error": str(e)}
    url = f"{base}/server/files/upload"
    try:
        with path.open("rb") as fh:
            r = requests.post(
                url,
                headers=headers,
                files={"file": (path.name, fh)},
                data={"root": "gcodes", "print": "false"},
                timeout=120,
            )
        r.raise_for_status()
        body = r.json()
    except Exception as e:
        return {"ok": False, "tool": "u1-upload", "error": f"upload failed: {e}"}
    return {
        "ok": True,
        "tool": "u1-upload",
        "path": str(path),
        "print_started": False,
        "response": body,
        "hint": "File is on the printer. Do not start until the operator confirms with an explicit start phrase.",
    }


def start_print(filename: str, confirm: str) -> dict:
    """Gated start. confirm must be the exact phrase START PRINT."""
    if confirm.strip() != "START PRINT":
        return {
            "ok": False,
            "tool": "u1-start",
            "error": "start refused: confirm phrase must be exactly 'START PRINT'",
            "hint": "A generic 'ok' is not enough. Operator must type START PRINT.",
        }
    try:
        import requests
    except ImportError:
        return {"ok": False, "tool": "u1-start", "error": "requests not installed"}
    try:
        base, headers = _base()
    except RuntimeError as e:
        return {"ok": False, "tool": "u1-start", "error": str(e)}
    url = f"{base}/printer/print/start"
    try:
        r = requests.post(url, headers=headers, data={"filename": filename}, timeout=30)
        r.raise_for_status()
        body = r.json()
    except Exception as e:
        return {"ok": False, "tool": "u1-start", "error": f"start failed: {e}"}
    return {"ok": True, "tool": "u1-start", "filename": filename, "response": body}


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    p = argparse.ArgumentParser(prog="u1 printer")
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("status")
    up = sub.add_parser("upload")
    up.add_argument("file", type=Path)
    st = sub.add_parser("start")
    st.add_argument("filename")
    st.add_argument("--confirm", required=True, help="must be exactly: START PRINT")
    args = p.parse_args(argv)
    if args.action == "status":
        return emit(status())
    if args.action == "upload":
        return emit(upload(args.file, print_started=False))
    return emit(start_print(args.filename, args.confirm))
