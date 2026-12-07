from __future__ import annotations

import re
import tempfile
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from u1tools.backends.base import (
    ACCEPTED_START_PHRASES,
    IDLE_PRINT_STATES,
    PrinterBackend,
    autonomy_gate,
)
from u1tools.gcode_check import extract_gcode_from_3mf, format_duration_it, validate_gcode_file
from u1tools.paths import repo_root

_CORE_OBJECTS = (
    "webhooks",
    "print_stats",
    "virtual_sdcard",
    "toolhead",
    "heater_bed",
    "idle_timeout",
)
_EXTRUDER_RE = re.compile(r"^extruder\d*$")


class MoonrakerGenericBackend(PrinterBackend):
    """Universal Klipper/Moonraker backend with dynamic `/printer/objects/list` discovery."""

    @property
    def backend_type(self) -> str:
        return "moonraker-generic"

    def _connection(self) -> tuple[str, dict[str, str]]:
        host = self.profile.effective_host()
        if not host:
            raise RuntimeError(
                "Printer host is not configured. Set PRINTER_HOST / SNAPMAKER_U1_HOST "
                "or run `python scripts/u1 profile set --host <IP>`."
            )
        port = self.profile.effective_port()
        headers: dict[str, str] = {}
        key = self.profile.effective_api_key()
        if key:
            headers["X-Api-Key"] = key
        scheme = "http"
        if host.startswith(("http://", "https://")):
            base = host.rstrip("/")
        else:
            base = f"{scheme}://{host}:{port}"
        return base, headers

    def _discover_objects(self, base: str, headers: dict[str, str], requests_mod) -> list[str]:
        """Query Klipper's available objects so we never query missing vendor-specific objects."""
        try:
            r = requests_mod.get(f"{base}/printer/objects/list", headers=headers, timeout=8)
            r.raise_for_status()
            available = set((r.json().get("result") or {}).get("objects") or [])
        except Exception:
            available = set()

        if not available:
            return list(self._fallback_objects())

        selected: list[str] = [obj for obj in _CORE_OBJECTS if obj in available]
        extruders = sorted(
            (obj for obj in available if _EXTRUDER_RE.match(obj)),
            key=lambda s: 0 if s == "extruder" else int(s.replace("extruder", "")),
        )
        selected.extend(extruders)
        sensors = sorted(
            obj
            for obj in available
            if obj.startswith(("filament_switch_sensor ", "filament_motion_sensor "))
        )
        selected.extend(sensors)
        for extra in self._extra_query_objects(available):
            if extra in available and extra not in selected:
                selected.append(extra)
        return selected

    def _fallback_objects(self) -> tuple[str, ...]:
        return ("webhooks", "print_stats", "virtual_sdcard", "toolhead", "extruder", "heater_bed")

    def _extra_query_objects(self, available: set[str]) -> list[str]:
        return []

    def _enrich_status(self, normalized: dict[str, Any], raw_status: dict[str, Any]) -> None:
        """Hook for vendor subclasses (e.g. Snapmaker U1 toolhead mapping)."""

    def status(self) -> dict[str, Any]:
        try:
            import requests
        except ImportError:
            return {"ok": False, "tool": "u1-status", "error": "requests not installed"}
        try:
            base, headers = self._connection()
        except RuntimeError as e:
            return {"ok": False, "tool": "u1-status", "backend": self.backend_type, "error": str(e)}

        objects = self._discover_objects(base, headers, requests)
        q = "&".join(objects)
        url = f"{base}/printer/objects/query?{q}"
        try:
            r = requests.get(url, headers=headers, timeout=8)
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            return {
                "ok": False,
                "tool": "u1-status",
                "backend": self.backend_type,
                "error": f"moonraker query failed: {e}",
                "url": url,
            }

        raw = (data.get("result") or {}).get("status") or {}
        webhooks = raw.get("webhooks") or {}
        toolhead = raw.get("toolhead") or {}
        stats = raw.get("print_stats") or {}
        vsd = raw.get("virtual_sdcard") or {}
        bed = raw.get("heater_bed") or {}

        extruders: dict[str, dict[str, Any]] = {}
        for k, v in raw.items():
            if _EXTRUDER_RE.match(k) and isinstance(v, dict):
                extruders[k] = {
                    "temperature": v.get("temperature"),
                    "target": v.get("target"),
                }

        filament_sensors: dict[str, dict[str, Any]] = {}
        for k, v in raw.items():
            if k.startswith(("filament_switch_sensor ", "filament_motion_sensor ")) and isinstance(v, dict):
                filament_sensors[k] = {
                    "enabled": v.get("enabled", True),
                    "filament_detected": v.get("filament_detected"),
                }

        klipper_state = webhooks.get("state")
        print_state = stats.get("state")
        vsd_active = bool(vsd.get("is_active", False))
        ready_to_print = (
            (klipper_state in (None, "ready"))
            and (print_state in IDLE_PRINT_STATES)
            and (not vsd_active)
        )

        payload: dict[str, Any] = {
            "ok": True,
            "tool": "u1-status",
            "backend": self.backend_type,
            "printer": self.profile.name,
            "autonomy_level": self.profile.autonomy_level,
            "url": url,
            "discovered_objects": objects,
            "klipper_state": klipper_state,
            "print_state": print_state,
            "filename": stats.get("filename"),
            "active_extruder": toolhead.get("extruder"),
            "extruders": extruders,
            "bed": {"temperature": bed.get("temperature"), "target": bed.get("target")},
            "filament_sensors": filament_sensors,
            "virtual_sdcard_active": vsd_active,
            "ready_to_print": ready_to_print,
            "raw": raw,
        }
        self._enrich_status(payload, raw)
        return payload

    def list_files(self) -> dict[str, Any]:
        try:
            import requests
        except ImportError:
            return {"ok": False, "tool": "u1-files", "error": "requests not installed"}
        try:
            base, headers = self._connection()
        except RuntimeError as e:
            return {"ok": False, "tool": "u1-files", "error": str(e)}
        url = f"{base}/server/files/list?root=gcodes"
        try:
            r = requests.get(url, headers=headers, timeout=10)
            r.raise_for_status()
            items = r.json().get("result") or []
        except Exception as e:
            return {"ok": False, "tool": "u1-files", "error": f"file list failed: {e}"}
        paths = [str(item.get("path")) for item in items if isinstance(item, dict) and item.get("path")]
        return {"ok": True, "tool": "u1-files", "count": len(paths), "files": paths}

    def _discover_camera_url(self, base: str, headers: dict[str, str], requests_mod) -> str | None:
        configured = self.profile.effective_camera_url()
        if configured:
            return configured
        try:
            r = requests_mod.get(f"{base}/server/webcams/list", headers=headers, timeout=6)
            r.raise_for_status()
            cams = (r.json().get("result") or {}).get("webcams") or []
            for cam in cams:
                if not cam.get("enabled", True):
                    continue
                snap = str(cam.get("snapshot_url") or "").strip()
                if snap:
                    if snap.startswith(("http://", "https://")):
                        return snap
                    # Strip Moonraker port 7125 when resolving relative /webcam/ paths if host serves webcam on port 80
                    host_root = re.sub(r":\d+$", "", base)
                    return urljoin(host_root + "/", snap.lstrip("/"))
        except Exception:
            pass
        return None

    def snapshot(self, out_path: Path | None = None) -> dict[str, Any]:
        try:
            import requests
        except ImportError:
            return {"ok": False, "tool": "u1-snapshot", "error": "requests not installed"}
        try:
            base, headers = self._connection()
        except RuntimeError as e:
            return {"ok": False, "tool": "u1-snapshot", "error": str(e)}

        cam_url = self._discover_camera_url(base, headers, requests)
        if not cam_url:
            return {
                "ok": False,
                "tool": "u1-snapshot",
                "configured": False,
                "error": "No camera snapshot URL configured or advertised by Moonraker.",
                "hint": "Set `camera_snapshot_url` via `u1 profile set --camera-url http://<IP>/webcam/?action=snapshot` or ask the operator to visually inspect the bed.",
            }

        sep = "&" if "?" in cam_url else "?"
        bust_url = f"{cam_url}{sep}_ts={int(time.time())}"
        max_age = int(self.profile.backend.get("camera_max_age_seconds") or 60)
        try:
            r = requests.get(
                bust_url,
                headers={**headers, "Cache-Control": "no-cache", "Pragma": "no-cache"},
                timeout=10,
            )
            r.raise_for_status()
            content = r.content
        except Exception as e:
            return {"ok": False, "tool": "u1-snapshot", "url": cam_url, "error": f"camera fetch failed: {e}"}

        is_jpeg = content.startswith(b"\xff\xd8\xff")
        is_png = content.startswith(b"\x89PNG\r\n\x1a\n")
        if len(content) < 100 or not (is_jpeg or is_png):
            return {
                "ok": False,
                "tool": "u1-snapshot",
                "url": cam_url,
                "error": "Camera endpoint did not return a valid JPEG/PNG image.",
            }

        age_seconds: float | None = None
        fresh = True
        last_mod = r.headers.get("Last-Modified")
        if last_mod:
            try:
                lm_dt = parsedate_to_datetime(last_mod)
                if lm_dt.tzinfo is None:
                    lm_dt = lm_dt.replace(tzinfo=timezone.utc)
                age_seconds = max(0.0, (datetime.now(timezone.utc) - lm_dt).total_seconds())
                if age_seconds > max_age:
                    fresh = False
            except Exception:
                pass

        ext = ".jpg" if is_jpeg else ".png"
        dest = out_path or (repo_root() / ".u1" / f"last_snapshot{ext}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)

        return {
            "ok": fresh,
            "tool": "u1-snapshot",
            "url": cam_url,
            "path": str(dest.resolve()),
            "bytes": len(content),
            "fresh": fresh,
            "age_seconds": None if age_seconds is None else round(age_seconds, 1),
            "max_age_seconds": max_age,
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "error": (
                None
                if fresh
                else f"Camera snapshot appears stale ({age_seconds:.0f}s > {max_age}s limit). Do not assume bed is clear."
            ),
            "hint": (
                "Inspect the image with vision AND still ask the human to confirm the build plate is clear."
                if fresh
                else "Snapshot is stale — require direct human inspection of the build plate."
            ),
        }

    def upload(self, path: Path, *, print_started: bool = False) -> dict[str, Any]:
        refusal = autonomy_gate(self.profile, 1, "upload")
        if refusal:
            return refusal
        if print_started:
            return {
                "ok": False,
                "tool": "u1-upload",
                "error": "refusing print=true on upload",
                "hint": "Upload is always print=false. Start is a separate gated command.",
            }
        try:
            import requests
        except ImportError:
            return {"ok": False, "tool": "u1-upload", "error": "requests not installed"}

        path = path.resolve()
        if not path.is_file():
            return {"ok": False, "tool": "u1-upload", "error": f"file not found: {path}"}

        # Validate G-code safety before uploading; extract .gcode if given a .gcode.3mf
        validation = validate_gcode_file(path, profile=self.profile)
        if not validation.get("ok"):
            return {
                "ok": False,
                "tool": "u1-upload",
                "path": str(path),
                "error": "Upload refused: file failed G-code safety validation.",
                "validation": validation,
                "hint": "Never upload unsliced 3MF or unsafe G-code. Slice with flattened profiles and fix errors first.",
            }

        upload_path = path
        upload_name = path.name
        tmp_cleanup: Path | None = None
        if path.suffix.lower() == ".3mf":
            stem = path.name[:-10] if path.name.lower().endswith(".gcode.3mf") else path.stem
            tmp_dir = Path(tempfile.mkdtemp(prefix="u1-upload-"))
            tmp_gcode = tmp_dir / f"{stem}.gcode"
            text, _ = extract_gcode_from_3mf(path, out_gcode=tmp_gcode)
            if not text:
                return {"ok": False, "tool": "u1-upload", "error": f"No G-code inside {path}"}
            upload_path = tmp_gcode
            upload_name = tmp_gcode.name
            tmp_cleanup = tmp_dir

        try:
            base, headers = self._connection()
        except RuntimeError as e:
            return {"ok": False, "tool": "u1-upload", "error": str(e)}

        url = f"{base}/server/files/upload"
        try:
            with upload_path.open("rb") as fh:
                r = requests.post(
                    url,
                    headers=headers,
                    files={"file": (upload_name, fh)},
                    data={"root": "gcodes", "print": "false"},
                    timeout=120,
                )
            r.raise_for_status()
            body = r.json()
        except Exception as e:
            return {"ok": False, "tool": "u1-upload", "error": f"upload failed: {e}"}
        finally:
            if tmp_cleanup and tmp_cleanup.exists():
                for child in tmp_cleanup.glob("*"):
                    child.unlink(missing_ok=True)
                tmp_cleanup.rmdir()

        remote_path = ((body.get("item") or {}).get("path")) or upload_name
        return {
            "ok": True,
            "tool": "u1-upload",
            "backend": self.backend_type,
            "path": str(path),
            "remote_filename": remote_path,
            "print_started": False,
            "summary_it": validation.get("summary_it"),
            "response": body,
            "hint": (
                f"Uploaded '{remote_path}' with print=false ({validation.get('summary_it')}). "
                "Do not start until preflight passes and the operator confirms with AVVIA STAMPA or START PRINT."
            ),
        }

    def _remote_metadata(self, filename: str, base: str, headers: dict[str, str], requests_mod) -> dict[str, Any] | None:
        try:
            r = requests_mod.get(
                f"{base}/server/files/metadata",
                params={"filename": filename},
                headers=headers,
                timeout=8,
            )
            r.raise_for_status()
            return (r.json().get("result")) or None
        except Exception:
            return None

    def _check_filament_and_nozzle(
        self,
        status_data: dict[str, Any],
        gcode_info: dict[str, Any] | None,
    ) -> list[dict[str, Any]]:
        checks: list[dict[str, Any]] = []
        sensors = status_data.get("filament_sensors") or {}
        if not sensors:
            checks.append(
                {
                    "name": "filament_sensors",
                    "status": "info",
                    "detail": "Printer does not expose filament sensors via Moonraker; ask operator to confirm filament is loaded.",
                }
            )
            return checks

        missing = [
            name
            for name, info in sensors.items()
            if info.get("enabled", True) and info.get("filament_detected") is False
        ]
        if missing:
            checks.append(
                {
                    "name": "filament_sensors",
                    "status": "fail",
                    "detail": f"Filament not detected on sensor(s): {', '.join(missing)}",
                }
            )
        else:
            checks.append(
                {
                    "name": "filament_sensors",
                    "status": "pass",
                    "detail": f"All enabled filament sensors report filament present ({len(sensors)}).",
                }
            )
        return checks

    def preflight(
        self,
        filename: str | None = None,
        *,
        local_file: Path | None = None,
        snapshot_out: Path | None = None,
    ) -> dict[str, Any]:
        """Deterministic pre-start safety verification in code (Autonomy Level 2 Safety Gate)."""
        try:
            import requests
        except ImportError:
            return {"ok": False, "tool": "u1-preflight", "error": "requests not installed"}

        checks: list[dict[str, Any]] = []
        gcode_validation: dict[str, Any] | None = None
        summary_it: str | None = None

        # 1. Autonomy check (informational unless starting)
        if self.profile.autonomy_level >= 2:
            checks.append({"name": "autonomy_level", "status": "pass", "detail": "Autonomy Level 2 (guided start) enabled."})
        else:
            checks.append(
                {
                    "name": "autonomy_level",
                    "status": "warn",
                    "detail": (
                        f"Autonomy level is {self.profile.autonomy_level}; "
                        "starting a print requires Level 2 (`u1 profile set --autonomy 2`)."
                    ),
                }
            )

        # 2. Live printer state check
        st = self.status()
        if not st.get("ok"):
            checks.append({"name": "printer_idle", "status": "fail", "detail": st.get("error", "printer unreachable")})
            return {
                "ok": False,
                "can_start": False,
                "tool": "u1-preflight",
                "backend": self.backend_type,
                "printer": self.profile.name,
                "checks": checks,
                "error": "Preflight failed: printer is unreachable.",
            }

        if st.get("ready_to_print"):
            checks.append(
                {
                    "name": "printer_idle",
                    "status": "pass",
                    "detail": f"Printer ready (klipper={st.get('klipper_state')}, state={st.get('print_state')}).",
                }
            )
        else:
            checks.append(
                {
                    "name": "printer_idle",
                    "status": "fail",
                    "detail": (
                        f"Printer is NOT idle: klipper_state={st.get('klipper_state')}, "
                        f"print_state={st.get('print_state')}, virtual_sdcard_active={st.get('virtual_sdcard_active')}."
                    ),
                }
            )

        # 3. Remote file existence check
        base, headers = self._connection()
        if filename:
            fl = self.list_files()
            if not fl.get("ok"):
                checks.append({"name": "remote_file_exists", "status": "fail", "detail": fl.get("error")})
            elif filename in (fl.get("files") or []):
                checks.append({"name": "remote_file_exists", "status": "pass", "detail": f"Remote file '{filename}' verified on printer."})
            else:
                checks.append(
                    {
                        "name": "remote_file_exists",
                        "status": "fail",
                        "detail": f"Remote file '{filename}' not found in Moonraker gcodes root.",
                    }
                )

        # 4. G-code validation (local file preferred, Moonraker metadata fallback)
        if local_file is not None:
            gcode_validation = validate_gcode_file(local_file, profile=self.profile)
            summary_it = gcode_validation.get("summary_it")
            if gcode_validation.get("ok"):
                checks.append({"name": "gcode_safety", "status": "pass", "detail": summary_it or "G-code safety checks passed."})
            else:
                err_codes = [i["code"] for i in gcode_validation.get("issues") or [] if i["severity"] == "error"]
                checks.append(
                    {
                        "name": "gcode_safety",
                        "status": "fail",
                        "detail": f"Local G-code failed safety validation: {err_codes}",
                    }
                )
        elif filename:
            meta = self._remote_metadata(filename, base, headers, requests)
            if meta:
                meta_errors: list[str] = []
                ext_t = meta.get("first_layer_extr_temp")
                bed_t = meta.get("first_layer_bed_temp")
                if isinstance(ext_t, (int, float)) and ext_t > self.profile.max_nozzle_temp:
                    meta_errors.append(f"extruder temp {ext_t} > {self.profile.max_nozzle_temp}")
                if isinstance(bed_t, (int, float)) and bed_t > self.profile.max_bed_temp:
                    meta_errors.append(f"bed temp {bed_t} > {self.profile.max_bed_temp}")
                noz = meta.get("nozzle_diameter")
                if isinstance(noz, (int, float)) and abs(noz - self.profile.nozzle_mm) > 0.02:
                    if self.profile.vendor == "snapmaker":
                        meta_errors.append(f"nozzle {noz} mm != profile {self.profile.nozzle_mm} mm")
                est_s = meta.get("estimated_time")
                weight = meta.get("filament_weight_total")
                parts = []
                if isinstance(est_s, (int, float)):
                    parts.append(f"Tempo stimato: {format_duration_it(int(est_s))}")
                if isinstance(weight, (int, float)):
                    parts.append(f"Filamento: ~{weight:.1f} g")
                summary_it = " · ".join(parts) if parts else None
                gcode_validation = {"metadata": meta, "summary_it": summary_it, "ok": not meta_errors}
                if meta_errors:
                    checks.append({"name": "gcode_safety", "status": "fail", "detail": "; ".join(meta_errors)})
                else:
                    checks.append(
                        {
                            "name": "gcode_safety",
                            "status": "pass",
                            "detail": summary_it or "Moonraker file metadata within profile temperature/nozzle limits.",
                        }
                    )
            else:
                checks.append(
                    {
                        "name": "gcode_safety",
                        "status": "warn",
                        "detail": "Moonraker metadata unavailable; pass --local-file for full G-code safety verification.",
                    }
                )

        # 5. Filament & nozzle hardware cross-check
        checks.extend(self._check_filament_and_nozzle(st, gcode_validation))

        # 6. Fresh camera snapshot (when available)
        snap = self.snapshot(out_path=snapshot_out)
        snapshot_path: str | None = None
        if snap.get("ok"):
            snapshot_path = snap.get("path")
            checks.append(
                {
                    "name": "camera_snapshot",
                    "status": "pass",
                    "detail": f"Fresh camera snapshot saved to {snapshot_path}.",
                }
            )
        elif snap.get("configured", True) is False:
            checks.append(
                {
                    "name": "camera_snapshot",
                    "status": "info",
                    "detail": "No camera configured; operator must visually confirm the build plate is empty.",
                }
            )
        else:
            checks.append(
                {
                    "name": "camera_snapshot",
                    "status": "warn",
                    "detail": snap.get("error", "Camera snapshot unavailable or stale; require direct human bed check."),
                }
            )

        hard_fails = [c for c in checks if c["status"] == "fail"]
        can_start = len(hard_fails) == 0 and self.profile.autonomy_level >= 2

        return {
            "ok": len(hard_fails) == 0,
            "can_start": can_start,
            "tool": "u1-preflight",
            "backend": self.backend_type,
            "printer": self.profile.name,
            "filename": filename,
            "autonomy_level": self.profile.autonomy_level,
            "summary_it": summary_it,
            "snapshot_path": snapshot_path,
            "checks": checks,
            "human_confirmation_prompt_it": (
                "Confermi che il piatto è libero e il filamento è pronto? "
                "Scrivi esattamente `AVVIA STAMPA` (o `START PRINT`) per avviare."
            ),
            "hint": (
                "All technical preflight gates passed. Ask the operator to verify the bed is clear and type AVVIA STAMPA or START PRINT."
                if can_start
                else "Resolve failing checks (or enable Level 2 autonomy) before attempting `u1 printer start`."
            ),
        }

    def start_print(
        self,
        filename: str,
        confirm: str,
        *,
        local_file: Path | None = None,
        snapshot_out: Path | None = None,
    ) -> dict[str, Any]:
        refusal = autonomy_gate(self.profile, 2, "start")
        if refusal:
            return refusal

        if confirm.strip() not in ACCEPTED_START_PHRASES:
            return {
                "ok": False,
                "tool": "u1-start",
                "error": f"start refused: confirm phrase must be exactly one of {ACCEPTED_START_PHRASES}",
                "hint": "A generic 'ok' is not enough. The operator must explicitly type AVVIA STAMPA or START PRINT.",
            }

        pf = self.preflight(filename, local_file=local_file, snapshot_out=snapshot_out)
        if not pf.get("can_start"):
            return {
                "ok": False,
                "tool": "u1-start",
                "error": "start refused: deterministic preflight check failed.",
                "preflight": pf,
            }

        try:
            import requests
        except ImportError:
            return {"ok": False, "tool": "u1-start", "error": "requests not installed"}
        try:
            base, headers = self._connection()
        except RuntimeError as e:
            return {"ok": False, "tool": "u1-start", "error": str(e)}

        url = f"{base}/printer/print/start"
        try:
            r = requests.post(url, headers=headers, data={"filename": filename}, timeout=30)
            r.raise_for_status()
            body = r.json()
        except Exception as e:
            return {"ok": False, "tool": "u1-start", "error": f"start failed: {e}"}

        return {
            "ok": True,
            "tool": "u1-start",
            "backend": self.backend_type,
            "printer": self.profile.name,
            "filename": filename,
            "preflight": pf,
            "response": body,
        }
