from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from u1tools.backends import get_backend
from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root
from u1tools.profile import PrinterProfile, load_profile


def status(*, profile: PrinterProfile | None = None) -> dict[str, Any]:
    return get_backend(profile).status()


def list_files(*, profile: PrinterProfile | None = None) -> dict[str, Any]:
    return get_backend(profile).list_files()


def snapshot(out_path: Path | None = None, *, profile: PrinterProfile | None = None) -> dict[str, Any]:
    return get_backend(profile).snapshot(out_path=out_path)


def upload(path: Path, *, print_started: bool = False, profile: PrinterProfile | None = None) -> dict[str, Any]:
    return get_backend(profile).upload(path, print_started=print_started)


def preflight(
    filename: str | None = None,
    *,
    local_file: Path | None = None,
    snapshot_out: Path | None = None,
    profile: PrinterProfile | None = None,
) -> dict[str, Any]:
    return get_backend(profile).preflight(filename, local_file=local_file, snapshot_out=snapshot_out)


def start_print(
    filename: str,
    confirm: str,
    *,
    local_file: Path | None = None,
    snapshot_out: Path | None = None,
    profile: PrinterProfile | None = None,
) -> dict[str, Any]:
    return get_backend(profile).start_print(
        filename,
        confirm,
        local_file=local_file,
        snapshot_out=snapshot_out,
    )


def main(argv: list[str] | None = None) -> int:
    load_dotenv(repo_root())
    p = argparse.ArgumentParser(prog="u1 printer")
    p.add_argument("--profile", type=Path, default=None, help="explicit printer profile JSON path")
    sub = p.add_subparsers(dest="action", required=True)

    sub.add_parser("status", help="query live printer status (dynamic Klipper objects)")
    sub.add_parser("files", help="list uploaded G-code files on printer")

    sn = sub.add_parser("snapshot", help="capture a fresh camera snapshot for bed clearance check")
    sn.add_argument("-o", "--out", type=Path, default=None)

    up = sub.add_parser("upload", help="validate and upload G-code with print=false (requires Level >= 1)")
    up.add_argument("file", type=Path)

    pf = sub.add_parser("preflight", help="run deterministic pre-start safety checks (Level 2 Safety Gate)")
    pf.add_argument("filename", nargs="?", default=None, help="remote G-code filename on printer")
    pf.add_argument("--local-file", type=Path, default=None, help="local .gcode or .gcode.3mf for full safety check")
    pf.add_argument("--snapshot-out", type=Path, default=None)

    st = sub.add_parser("start", help="start print after preflight + explicit operator phrase (requires Level 2)")
    st.add_argument("filename")
    st.add_argument("--confirm", required=True, help="must be exactly: AVVIA STAMPA or START PRINT")
    st.add_argument("--local-file", type=Path, default=None, help="local .gcode or .gcode.3mf for full G-code check")
    st.add_argument("--snapshot-out", type=Path, default=None)

    args = p.parse_args(argv)
    profile, _, _ = load_profile(explicit_path=args.profile)

    if args.action == "status":
        return emit(status(profile=profile))
    if args.action == "files":
        return emit(list_files(profile=profile))
    if args.action == "snapshot":
        return emit(snapshot(args.out, profile=profile))
    if args.action == "upload":
        return emit(upload(args.file, print_started=False, profile=profile))
    if args.action == "preflight":
        return emit(
            preflight(
                args.filename,
                local_file=args.local_file,
                snapshot_out=args.snapshot_out,
                profile=profile,
            )
        )
    return emit(
        start_print(
            args.filename,
            args.confirm,
            local_file=args.local_file,
            snapshot_out=args.snapshot_out,
            profile=profile,
        )
    )
