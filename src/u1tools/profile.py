from __future__ import annotations

import argparse
import copy
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from u1tools.iojson import emit
from u1tools.paths import load_dotenv, repo_root, safe_int

PROFILE_REL_PATH = Path(".u1") / "profile.json"
VALID_BACKENDS = ("none", "moonraker-u1", "moonraker-generic")
VALID_SLICERS = ("snapmaker-orca", "orcaslicer", "bambu-studio", "prusaslicer", "cura", "none")


def default_tool_labels(extruders: int, *, vendor: str = "generic") -> list[dict[str, str]]:
    labels: list[dict[str, str]] = []
    for i in range(max(1, extruders)):
        if vendor == "snapmaker":
            display = f"Toolhead {i + 1}"
        elif vendor == "bambu" and extruders > 1:
            display = f"AMS Slot {i + 1}"
        else:
            display = f"Estrusore {i + 1}"
        klipper = "extruder" if i == 0 else f"extruder{i}"
        labels.append({"tool": f"T{i}", "display": display, "klipper": klipper})
    return labels


@dataclass
class PrinterProfile:
    schema_version: int = 1
    id: str = "snapmaker-u1"
    name: str = "Snapmaker U1"
    vendor: str = "snapmaker"
    kinematics: str = "corexy-toolchanger"
    bed_mm: list[float] = field(default_factory=lambda: [270.0, 270.0, 270.0])
    safe_bed_mm: list[float] = field(default_factory=lambda: [250.0, 250.0, 250.0])
    extruders: int = 4
    tool_labels: list[dict[str, str]] = field(default_factory=lambda: default_tool_labels(4, vendor="snapmaker"))
    nozzle_mm: float = 0.4
    min_wall_mm: float = 0.8
    overhang_deg: float = 45.0
    max_nozzle_temp: int = 300
    max_bed_temp: int = 100
    materials: list[str] = field(default_factory=lambda: ["PLA", "PETG", "TPU", "PVA"])
    gcode_flavor: str = "klipper"
    required_start_macros: list[str] = field(default_factory=lambda: ["PRINT_START"])
    expected_printer_id_contains: str = "Snapmaker U1"
    slicer: dict[str, Any] = field(
        default_factory=lambda: {
            "type": "snapmaker-orca",
            "bin": "",
            "machine_profile": "",
            "process_profile": "",
            "filament_profiles": [],
        }
    )
    backend: dict[str, Any] = field(
        default_factory=lambda: {
            "type": "moonraker-u1",
            "host": "",
            "port": 7125,
            "api_key_env": "SNAPMAKER_U1_API_KEY",
            "camera_snapshot_url": "",
            "camera_max_age_seconds": 60,
        }
    )
    autonomy_level: int = 0
    docs: str = "printers/snapmaker_u1.md"

    def valid_tools(self) -> tuple[str, ...]:
        return tuple(f"T{i}" for i in range(max(1, int(self.extruders))))

    def tool_info(self, tool: str) -> dict[str, str]:
        t = tool.upper()
        for entry in self.tool_labels:
            if str(entry.get("tool", "")).upper() == t:
                return entry
        idx = int(t[1:]) if t.startswith("T") and t[1:].isdigit() else 0
        return {
            "tool": t,
            "display": f"Toolhead {idx + 1}" if self.vendor == "snapmaker" else f"Estrusore {idx + 1}",
            "klipper": "extruder" if idx == 0 else f"extruder{idx}",
        }

    def effective_host(self) -> str:
        host = str(self.backend.get("host") or "").strip()
        if host:
            return host
        return (os.environ.get("PRINTER_HOST") or os.environ.get("SNAPMAKER_U1_HOST") or "").strip()

    def effective_port(self) -> int:
        env_port = os.environ.get("PRINTER_PORT") or os.environ.get("SNAPMAKER_U1_PORT")
        if env_port and env_port.strip():
            return safe_int(env_port, 7125)
        return safe_int(self.backend.get("port"), 7125)

    def effective_api_key(self) -> str:
        key_env = str(self.backend.get("api_key_env") or "PRINTER_API_KEY").strip()
        for name in (key_env, "PRINTER_API_KEY", "SNAPMAKER_U1_API_KEY"):
            val = os.environ.get(name, "").strip()
            if val:
                return val
        return ""

    def effective_camera_url(self) -> str:
        url = str(self.backend.get("camera_snapshot_url") or "").strip()
        if url:
            return url
        return os.environ.get("PRINTER_CAMERA_URL", "").strip()

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "id": self.id,
            "name": self.name,
            "vendor": self.vendor,
            "kinematics": self.kinematics,
            "bed_mm": [float(x) for x in self.bed_mm],
            "safe_bed_mm": [float(x) for x in self.safe_bed_mm],
            "extruders": int(self.extruders),
            "tool_labels": copy.deepcopy(self.tool_labels),
            "nozzle_mm": float(self.nozzle_mm),
            "min_wall_mm": float(self.min_wall_mm),
            "overhang_deg": float(self.overhang_deg),
            "max_nozzle_temp": int(self.max_nozzle_temp),
            "max_bed_temp": int(self.max_bed_temp),
            "materials": list(self.materials),
            "gcode_flavor": self.gcode_flavor,
            "required_start_macros": list(self.required_start_macros),
            "expected_printer_id_contains": self.expected_printer_id_contains,
            "slicer": copy.deepcopy(self.slicer),
            "backend": copy.deepcopy(self.backend),
            "autonomy_level": int(self.autonomy_level),
            "docs": self.docs,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PrinterProfile:
        base = cls()
        raw = dict(data)
        extruders = max(1, safe_int(raw.get("extruders"), base.extruders))
        vendor = str(raw.get("vendor") or base.vendor)
        nozzle = float(raw.get("nozzle_mm", base.nozzle_mm))
        min_wall = float(raw.get("min_wall_mm", round(nozzle * 2.0, 3)))

        bed = [float(x) for x in (raw.get("bed_mm") or base.bed_mm)]
        if len(bed) != 3:
            raise ValueError("bed_mm must have exactly 3 numeric values [X, Y, Z]")
        safe_bed = [float(x) for x in (raw.get("safe_bed_mm") or [max(10.0, b - 15.0) for b in bed])]
        if len(safe_bed) != 3:
            raise ValueError("safe_bed_mm must have exactly 3 numeric values [X, Y, Z]")

        tool_labels = raw.get("tool_labels")
        if not isinstance(tool_labels, list) or len(tool_labels) < extruders:
            tool_labels = default_tool_labels(extruders, vendor=vendor)

        slicer = copy.deepcopy(base.slicer)
        if isinstance(raw.get("slicer"), dict):
            slicer.update(raw["slicer"])
        if not isinstance(slicer.get("filament_profiles"), list):
            slicer["filament_profiles"] = []

        backend = copy.deepcopy(base.backend)
        if isinstance(raw.get("backend"), dict):
            backend.update(raw["backend"])
        backend["port"] = safe_int(backend.get("port"), 7125)
        backend["camera_max_age_seconds"] = safe_int(backend.get("camera_max_age_seconds"), 60)
        btype = str(backend.get("type") or "none").strip()
        if btype not in VALID_BACKENDS:
            raise ValueError(f"unsupported backend.type '{btype}'; expected one of {VALID_BACKENDS}")
        backend["type"] = btype

        autonomy = safe_int(raw.get("autonomy_level"), 0)
        if autonomy not in (0, 1, 2):
            raise ValueError(f"autonomy_level must be 0, 1, or 2; got {autonomy}")

        return cls(
            schema_version=safe_int(raw.get("schema_version"), 1),
            id=str(raw.get("id") or base.id),
            name=str(raw.get("name") or base.name),
            vendor=vendor,
            kinematics=str(raw.get("kinematics") or base.kinematics),
            bed_mm=bed,
            safe_bed_mm=safe_bed,
            extruders=extruders,
            tool_labels=tool_labels,
            nozzle_mm=nozzle,
            min_wall_mm=min_wall,
            overhang_deg=float(raw.get("overhang_deg", base.overhang_deg)),
            max_nozzle_temp=safe_int(raw.get("max_nozzle_temp"), base.max_nozzle_temp),
            max_bed_temp=safe_int(raw.get("max_bed_temp"), base.max_bed_temp),
            materials=[str(m) for m in (raw.get("materials") or base.materials)],
            gcode_flavor=str(raw.get("gcode_flavor", "")),
            required_start_macros=[str(m) for m in (raw.get("required_start_macros") or [])],
            expected_printer_id_contains=str(raw.get("expected_printer_id_contains", "")),
            slicer=slicer,
            backend=backend,
            autonomy_level=autonomy,
            docs=str(raw.get("docs") or ""),
        )


def profile_path(root: Path | None = None) -> Path:
    override = os.environ.get("U1_PROFILE_PATH", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return (root or repo_root()) / PROFILE_REL_PATH


def presets_dir(root: Path | None = None) -> Path:
    return (root or repo_root()) / "printers"


def is_profile_configured(root: Path | None = None) -> bool:
    return profile_path(root).is_file()


def list_presets(root: Path | None = None) -> list[dict[str, Any]]:
    pdir = presets_dir(root)
    if not pdir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for f in sorted(pdir.glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            prof = PrinterProfile.from_dict(data)
            out.append(
                {
                    "id": prof.id,
                    "name": prof.name,
                    "vendor": prof.vendor,
                    "bed_mm": prof.bed_mm,
                    "extruders": prof.extruders,
                    "nozzle_mm": prof.nozzle_mm,
                    "slicer": prof.slicer.get("type"),
                    "backend": prof.backend.get("type"),
                    "file": str(f),
                }
            )
        except Exception:
            continue
    return out


def load_preset(preset_id: str, root: Path | None = None) -> PrinterProfile:
    pdir = presets_dir(root)
    slug = preset_id.strip().lower().replace("_", "-")
    for f in sorted(pdir.glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        file_slug = f.stem.lower().replace("_", "-")
        data_id = str(data.get("id", "")).lower().replace("_", "-")
        if slug in {file_slug, data_id}:
            return PrinterProfile.from_dict(data)
    available = [p["id"] for p in list_presets(root)]
    raise FileNotFoundError(f"Unknown printer preset '{preset_id}'. Available: {', '.join(available)}")


def load_profile(root: Path | None = None, *, explicit_path: Path | None = None) -> tuple[PrinterProfile, bool, Path]:
    """Return (profile, configured_on_disk, path).

    Falls back to the Snapmaker U1 preset if `.u1/profile.json` has not been created yet,
    so existing workflows continue to work while signaling `configured=False` to discovery.
    """
    base = root or repo_root()
    p = explicit_path.resolve() if explicit_path else profile_path(base)
    if p.is_file():
        data = json.loads(p.read_text(encoding="utf-8"))
        return PrinterProfile.from_dict(data), True, p
    u1_preset = presets_dir(base) / "snapmaker_u1.json"
    if u1_preset.is_file():
        data = json.loads(u1_preset.read_text(encoding="utf-8"))
        return PrinterProfile.from_dict(data), False, p
    return PrinterProfile(), False, p


def save_profile(profile: PrinterProfile, root: Path | None = None, *, explicit_path: Path | None = None) -> Path:
    p = explicit_path.resolve() if explicit_path else profile_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(profile.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return p


def parse_vec3(raw: str) -> list[float]:
    parts = [x.strip() for x in raw.replace("x", ",").replace("X", ",").split(",") if x.strip()]
    if len(parts) != 3:
        raise ValueError(f"expected 3 dimensions like '220,220,250' or '220x220x250', got '{raw}'")
    vals = [float(x) for x in parts]
    if any(v <= 0 for v in vals):
        raise ValueError("bed dimensions must be positive numbers in mm")
    return vals


def main(argv: list[str] | None = None) -> int:
    root = repo_root()
    load_dotenv(root)
    p = argparse.ArgumentParser(prog="u1 profile")
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("show", help="show active printer profile")
    sub.add_parser("list-presets", help="list built-in printer presets")

    s = sub.add_parser("set", help="update fields on the active printer profile")
    s.add_argument("--name", default=None)
    s.add_argument("--bed", default=None, help="X,Y,Z in mm (e.g. 220,220,250)")
    s.add_argument("--safe-bed", default=None, help="X,Y,Z safe box in mm")
    s.add_argument("--extruders", type=int, default=None)
    s.add_argument("--nozzle", type=float, default=None)
    s.add_argument("--max-nozzle-temp", type=int, default=None)
    s.add_argument("--max-bed-temp", type=int, default=None)
    s.add_argument("--slicer", choices=VALID_SLICERS, default=None)
    s.add_argument("--slicer-bin", default=None)
    s.add_argument("--backend", choices=VALID_BACKENDS, default=None)
    s.add_argument("--host", default=None)
    s.add_argument("--port", type=int, default=None)
    s.add_argument("--camera-url", default=None)
    s.add_argument("--autonomy", type=int, choices=(0, 1, 2), default=None)

    args = p.parse_args(argv)
    if args.action == "list-presets":
        return emit({"ok": True, "tool": "u1-profile", "presets": list_presets(root)})

    profile, configured, ppath = load_profile(root)
    if args.action == "show":
        return emit(
            {
                "ok": True,
                "tool": "u1-profile",
                "configured": configured,
                "path": str(ppath),
                "profile": profile.to_dict(),
                "effective": {
                    "host": profile.effective_host() or None,
                    "port": profile.effective_port(),
                    "camera_url": profile.effective_camera_url() or None,
                },
            }
        )

    try:
        if args.name is not None:
            profile.name = args.name
        if args.bed is not None:
            profile.bed_mm = parse_vec3(args.bed)
            if args.safe_bed is None:
                profile.safe_bed_mm = [max(10.0, b - 15.0) for b in profile.bed_mm]
        if args.safe_bed is not None:
            profile.safe_bed_mm = parse_vec3(args.safe_bed)
        if args.extruders is not None:
            profile.extruders = max(1, args.extruders)
            profile.tool_labels = default_tool_labels(profile.extruders, vendor=profile.vendor)
        if args.nozzle is not None:
            profile.nozzle_mm = float(args.nozzle)
            profile.min_wall_mm = round(profile.nozzle_mm * 2.0, 3)
        if args.max_nozzle_temp is not None:
            profile.max_nozzle_temp = args.max_nozzle_temp
        if args.max_bed_temp is not None:
            profile.max_bed_temp = args.max_bed_temp
        if args.slicer is not None:
            profile.slicer["type"] = args.slicer
        if args.slicer_bin is not None:
            profile.slicer["bin"] = args.slicer_bin
        if args.backend is not None:
            profile.backend["type"] = args.backend
        if args.host is not None:
            profile.backend["host"] = args.host.strip()
        if args.port is not None:
            profile.backend["port"] = args.port
        if args.camera_url is not None:
            profile.backend["camera_snapshot_url"] = args.camera_url.strip()
        if args.autonomy is not None:
            profile.autonomy_level = args.autonomy
        validated = PrinterProfile.from_dict(profile.to_dict())
    except Exception as exc:
        return emit({"ok": False, "tool": "u1-profile", "error": str(exc)})

    saved = save_profile(validated, root)
    return emit(
        {
            "ok": True,
            "tool": "u1-profile",
            "path": str(saved),
            "profile": validated.to_dict(),
        }
    )
