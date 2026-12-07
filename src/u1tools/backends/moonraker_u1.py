from __future__ import annotations

from typing import Any

from u1tools.backends.moonraker import MoonrakerGenericBackend


class MoonrakerU1Backend(MoonrakerGenericBackend):
    """Snapmaker U1 Moonraker backend (4 toolheads T0–T3, print_task_config, filament_detect)."""

    @property
    def backend_type(self) -> str:
        return "moonraker-u1"

    def _fallback_objects(self) -> tuple[str, ...]:
        return (
            "webhooks",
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

    def _extra_query_objects(self, available: set[str]) -> list[str]:
        return ["print_task_config", "filament_detect"]

    def _enrich_status(self, normalized: dict[str, Any], raw_status: dict[str, Any]) -> None:
        ptc = raw_status.get("print_task_config") or {}
        fdet = raw_status.get("filament_detect") or {}
        exist_list = ptc.get("filament_exist") if isinstance(ptc.get("filament_exist"), list) else []
        type_list = ptc.get("filament_type") if isinstance(ptc.get("filament_type"), list) else []
        color_list = ptc.get("filament_color") if isinstance(ptc.get("filament_color"), list) else []

        toolheads: list[dict[str, Any]] = []
        active_ext = normalized.get("active_extruder")
        for idx in range(4):
            klipper_name = "extruder" if idx == 0 else f"extruder{idx}"
            ext_raw = raw_status.get(klipper_name) or {}
            toolheads.append(
                {
                    "tool": f"T{idx}",
                    "touchscreen": f"Toolhead {idx + 1}",
                    "klipper": klipper_name,
                    "active": active_ext == klipper_name,
                    "temperature": ext_raw.get("temperature"),
                    "target": ext_raw.get("target"),
                    "filament_present": exist_list[idx] if idx < len(exist_list) else None,
                    "filament_type": type_list[idx] if idx < len(type_list) else None,
                    "filament_color": color_list[idx] if idx < len(color_list) else None,
                }
            )
        normalized["toolheads"] = toolheads
        normalized["print_task_config"] = ptc
        normalized["filament_detect"] = fdet
        normalized["hint"] = (
            "Do not trust object `extruder` alone — it can be PARKED while extruder1 prints. "
            "T0=Toolhead 1=extruder … T3=Toolhead 4=extruder3."
        )

    def _check_filament_and_nozzle(
        self,
        status_data: dict[str, Any],
        gcode_info: dict[str, Any] | None,
    ) -> list[dict[str, Any]]:
        checks: list[dict[str, Any]] = []
        toolheads = status_data.get("toolheads") or []
        if not toolheads:
            return super()._check_filament_and_nozzle(status_data, gcode_info)

        used_tools_raw = ((gcode_info or {}).get("tools") or {}).get("used") or ["T0"]
        used_indices = [int(t[1:]) for t in used_tools_raw if str(t).startswith("T") and str(t)[1:].isdigit()]
        if not used_indices:
            used_indices = [0]

        gcode_types = ((gcode_info or {}).get("metadata") or {}).get("filament_types") or []
        problems: list[str] = []
        verified: list[str] = []

        for idx in used_indices:
            if idx >= len(toolheads):
                problems.append(f"T{idx} exceeds Snapmaker U1 4 toolheads")
                continue
            th = toolheads[idx]
            label = f"{th['tool']} ({th['touchscreen']})"
            if th.get("filament_present") is False:
                problems.append(f"{label}: no filament loaded")
                continue
            loaded_type = str(th.get("filament_type") or "").strip().upper()
            expected_type = str(gcode_types[idx]).strip().upper() if idx < len(gcode_types) else ""
            if loaded_type and expected_type and loaded_type != expected_type:
                problems.append(f"{label}: loaded {loaded_type}, G-code expects {expected_type}")
            else:
                verified.append(f"{label}={loaded_type or 'OK'}")

        if problems:
            checks.append(
                {
                    "name": "u1_toolheads_filament",
                    "status": "fail",
                    "detail": "; ".join(problems),
                }
            )
        else:
            checks.append(
                {
                    "name": "u1_toolheads_filament",
                    "status": "pass",
                    "detail": f"Toolheads verified: {', '.join(verified)}",
                }
            )
        return checks
