from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root, which_openscad

INNER_LOOP_HINT = (
    "Feed stderr back into the next CAD edit. Cap the inner compile loop at 3 attempts, "
    "then escalate with HUMAN_REVIEW."
)


def _compile_scad(src: Path, out: Path, timeout: int) -> dict:
    binary = which_openscad()
    if binary is None:
        return {
            "ok": False,
            "tool": "u1-compile",
            "engine": "openscad",
            "error": "OpenSCAD CLI not found. Run `python scripts/u1 doctor`.",
            "hint": INNER_LOOP_HINT,
        }
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(binary), "-o", str(out), str(src)]
    t0 = time.monotonic()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "tool": "u1-compile",
            "engine": "openscad",
            "src": str(src),
            "cmd": cmd,
            "error": f"timeout after {timeout}s",
            "hint": INNER_LOOP_HINT,
        }
    elapsed = round(time.monotonic() - t0, 3)
    ok = p.returncode == 0 and out.is_file() and out.stat().st_size > 80
    payload = {
        "ok": ok,
        "tool": "u1-compile",
        "engine": "openscad",
        "src": str(src),
        "output": str(out) if out.exists() else None,
        "bytes": out.stat().st_size if out.exists() else 0,
        "returncode": p.returncode,
        "seconds": elapsed,
        "cmd": cmd,
        "stdout": p.stdout[-8000:],
        "stderr": p.stderr[-8000:],
        "hint": None if ok else INNER_LOOP_HINT,
    }
    if not ok and p.returncode == 0:
        payload["error"] = "OpenSCAD exited 0 but produced no usable mesh"
    elif not ok:
        payload["error"] = (p.stderr or p.stdout or "compile failed")[-4000:]
    return payload


def _compile_python(src: Path, out: Path, timeout: int) -> dict:
    out.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["U1_COMPILE_OUT"] = str(out)
    cmd = [sys.executable, str(src), str(out)]
    t0 = time.monotonic()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, cwd=str(src.parent))
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "tool": "u1-compile",
            "engine": "python",
            "src": str(src),
            "error": f"timeout after {timeout}s",
            "hint": INNER_LOOP_HINT,
        }
    elapsed = round(time.monotonic() - t0, 3)
    produced = out if out.is_file() else None
    if produced is None:
        sibling = src.with_suffix(".stl")
        if sibling.is_file():
            produced = sibling
    ok = p.returncode == 0 and produced is not None and produced.stat().st_size > 80
    payload = {
        "ok": ok,
        "tool": "u1-compile",
        "engine": "python",
        "src": str(src),
        "output": str(produced) if produced else None,
        "bytes": produced.stat().st_size if produced else 0,
        "returncode": p.returncode,
        "seconds": elapsed,
        "cmd": cmd,
        "stdout": p.stdout[-8000:],
        "stderr": p.stderr[-8000:],
        "hint": None if ok else (
            INNER_LOOP_HINT
            + " Python CAD scripts must write the mesh to sys.argv[1] (or $U1_COMPILE_OUT)."
        ),
    }
    if not ok:
        payload["error"] = (p.stderr or p.stdout or "python CAD script failed or did not write an STL")[-4000:]
    return payload


def compile_model(src: Path, out: Path | None = None, timeout: int = 120) -> dict:
    src = src.resolve()
    if not src.is_file():
        return {"ok": False, "tool": "u1-compile", "error": f"source not found: {src}"}
    suffix = src.suffix.lower()
    if out is None:
        out = src.with_suffix(".stl")
    out = out.resolve()
    if suffix == ".scad":
        return _compile_scad(src, out, timeout)
    if suffix == ".py":
        return _compile_python(src, out, timeout)
    return {
        "ok": False,
        "tool": "u1-compile",
        "error": f"unsupported source {suffix}; expected .scad or .py",
        "hint": "Write OpenSCAD (.scad) by default. Python is CadQuery/build123d only.",
    }


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    p = argparse.ArgumentParser(prog="u1 compile")
    p.add_argument("src", type=Path)
    p.add_argument("-o", "--out", type=Path, default=None)
    p.add_argument("--timeout", type=int, default=120)
    args = p.parse_args(argv)
    return emit(compile_model(args.src, args.out, args.timeout))
