from pathlib import Path
from email.utils import formatdate
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from u1tools.backends import get_backend  # noqa: E402
from u1tools.profile import PrinterProfile  # noqa: E402

VALID_KLIPPER_GCODE = """\
; gcode_flavor = klipper
; layer_height = 0.20
; filament_type = PLA
; filament_density = 1.24
; nozzle_diameter = 0.4
; estimated printing time (normal mode) = 25m 0s
; filament used [g] = 15.0
PRINT_START
T0
M109 S210
M190 S60
G90
M82
G1 X20 Y20 Z0.2 E2.0
PRINT_END
"""

FAKE_JPEG = b"\xff\xd8\xff\xe0" + (b"\x00" * 200) + b"\xff\xd9"


class _FakeResponse:
    def __init__(self, json_body=None, *, content=b"", headers=None, status_code=200):
        self._json = json_body
        self.content = content
        self.headers = headers or {}
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._json


def test_none_backend_is_slicer_first(tmp_path):
    prof = PrinterProfile(
        id="fdm-generic",
        name="Prusa MK4",
        backend={"type": "none", "host": "", "port": 7125, "api_key_env": "PRINTER_API_KEY", "camera_snapshot_url": "", "camera_max_age_seconds": 60},
        autonomy_level=0,
    )
    be = get_backend(prof)
    st = be.status()
    assert st["ok"] is True
    assert st["mode"] == "slicer-first"
    up = be.upload(tmp_path / "x.gcode")
    assert up["ok"] is False


def test_moonraker_generic_discovers_klipper_objects_dynamically(monkeypatch):
    prof = PrinterProfile(
        id="klipper-generic",
        name="Voron 2.4",
        vendor="voron",
        extruders=1,
        required_start_macros=[],
        expected_printer_id_contains="",
        backend={"type": "moonraker-generic", "host": "192.168.1.50", "port": 7125, "api_key_env": "PRINTER_API_KEY", "camera_snapshot_url": "", "camera_max_age_seconds": 60},
        autonomy_level=1,
    )
    queried_urls: list[str] = []

    def fake_get(url, **_kw):
        queried_urls.append(url)
        if "/printer/objects/list" in url:
            return _FakeResponse(
                {
                    "result": {
                        "objects": [
                            "webhooks",
                            "print_stats",
                            "virtual_sdcard",
                            "toolhead",
                            "extruder",
                            "heater_bed",
                            "filament_switch_sensor runout",
                        ]
                    }
                }
            )
        return _FakeResponse(
            {
                "result": {
                    "status": {
                        "webhooks": {"state": "ready"},
                        "print_stats": {"state": "standby", "filename": ""},
                        "virtual_sdcard": {"is_active": False},
                        "toolhead": {"extruder": "extruder"},
                        "extruder": {"temperature": 25.0, "target": 0.0},
                        "heater_bed": {"temperature": 24.0, "target": 0.0},
                        "filament_switch_sensor runout": {"enabled": True, "filament_detected": True},
                    }
                }
            }
        )

    import requests

    monkeypatch.setattr(requests, "get", fake_get)
    st = get_backend(prof).status()
    assert st["ok"] is True
    assert st["ready_to_print"] is True
    query_url = [u for u in queried_urls if "/printer/objects/query" in u][0]
    assert "print_task_config" not in query_url
    assert "extruder1" not in query_url
    assert "filament_switch_sensor runout" in query_url


def test_autonomy_levels_and_safety_gates_in_code(tmp_path, monkeypatch):
    gcode = tmp_path / "job.gcode"
    gcode.write_text(VALID_KLIPPER_GCODE, encoding="utf-8")

    # Level 0 blocks upload AND start
    prof_l0 = PrinterProfile(
        id="klipper-generic",
        vendor="voron",
        extruders=1,
        required_start_macros=[],
        expected_printer_id_contains="",
        backend={"type": "moonraker-generic", "host": "10.0.0.5", "port": 7125, "api_key_env": "PRINTER_API_KEY", "camera_snapshot_url": "", "camera_max_age_seconds": 60},
        autonomy_level=0,
    )
    assert get_backend(prof_l0).upload(gcode)["ok"] is False
    assert get_backend(prof_l0).start_print("job.gcode", "AVVIA STAMPA")["ok"] is False

    # Level 1 allows upload (print=false), refuses print=true, refuses start
    prof_l1 = PrinterProfile.from_dict({**prof_l0.to_dict(), "autonomy_level": 1})
    posted: list[tuple[str, dict]] = []

    def fake_post(url, data=None, **_kw):
        posted.append((url, dict(data or {})))
        return _FakeResponse({"item": {"path": "job.gcode"}})

    import requests

    monkeypatch.setattr(requests, "post", fake_post)
    be1 = get_backend(prof_l1)
    assert be1.upload(gcode, print_started=True)["ok"] is False
    up = be1.upload(gcode, print_started=False)
    assert up["ok"] is True
    assert up["print_started"] is False
    assert posted[0][1]["print"] == "false"
    assert be1.start_print("job.gcode", "AVVIA STAMPA")["ok"] is False


def test_preflight_and_gated_start_u1_blocks_mismatch_and_allows_verified(tmp_path, monkeypatch):
    gcode = tmp_path / "part.gcode"
    gcode.write_text(
        VALID_KLIPPER_GCODE.replace("; gcode_flavor = klipper", "; printer_settings_id = Snapmaker U1 (0.4 nozzle)\n; gcode_flavor = klipper"),
        encoding="utf-8",
    )

    state = {
        "print_state": "standby",
        "filament_type": ["PLA", "PETG", "PLA", "PLA"],
        "filament_exist": [True, True, False, False],
        "remote_files": [{"path": "part.gcode"}],
        "cam_age_sec": 5,
    }

    def fake_get(url, **_kw):
        if "/printer/objects/list" in url:
            return _FakeResponse(
                {
                    "result": {
                        "objects": [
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
                        ]
                    }
                }
            )
        if "/printer/objects/query" in url:
            return _FakeResponse(
                {
                    "result": {
                        "status": {
                            "webhooks": {"state": "ready"},
                            "print_stats": {"state": state["print_state"], "filename": ""},
                            "virtual_sdcard": {"is_active": state["print_state"] == "printing"},
                            "toolhead": {"extruder": "extruder"},
                            "extruder": {"temperature": 25.0, "target": 0.0},
                            "extruder1": {"temperature": 24.0, "target": 0.0},
                            "extruder2": {"temperature": 24.0, "target": 0.0},
                            "extruder3": {"temperature": 24.0, "target": 0.0},
                            "heater_bed": {"temperature": 23.0, "target": 0.0},
                            "print_task_config": {
                                "filament_exist": state["filament_exist"],
                                "filament_type": state["filament_type"],
                                "filament_color": ["#FFFFFF", "#000000", "", ""],
                            },
                            "filament_detect": {},
                        }
                    }
                }
            )
        if "/server/files/list" in url:
            return _FakeResponse({"result": state["remote_files"]})
        if "webcam" in url:
            lm = formatdate(time.time() - state["cam_age_sec"], usegmt=True)
            return _FakeResponse(content=FAKE_JPEG, headers={"Last-Modified": lm})
        return _FakeResponse({})

    starts: list[str] = []

    def fake_post(url, data=None, **_kw):
        starts.append(url)
        return _FakeResponse({"result": "ok"})

    import requests

    monkeypatch.setattr(requests, "get", fake_get)
    monkeypatch.setattr(requests, "post", fake_post)

    prof = PrinterProfile(
        backend={
            "type": "moonraker-u1",
            "host": "192.168.1.40",
            "port": 7125,
            "api_key_env": "SNAPMAKER_U1_API_KEY",
            "camera_snapshot_url": "http://192.168.1.40/webcam/?action=snapshot",
            "camera_max_age_seconds": 60,
        },
        autonomy_level=2,
    )
    be = get_backend(prof)

    # 1. Generic "ok" phrase is refused
    assert be.start_print("part.gcode", "ok", local_file=gcode)["ok"] is False
    assert starts == []

    # 2. Busy printer blocks start even with AVVIA STAMPA
    state["print_state"] = "printing"
    res_busy = be.start_print("part.gcode", "AVVIA STAMPA", local_file=gcode, snapshot_out=tmp_path / "snap.jpg")
    assert res_busy["ok"] is False
    assert starts == []

    # 3. Loaded filament mismatch on T0 (PETG loaded, G-code expects PLA) blocks start
    state["print_state"] = "standby"
    state["filament_type"] = ["PETG", "PLA", "PLA", "PLA"]
    res_mat = be.start_print("part.gcode", "AVVIA STAMPA", local_file=gcode, snapshot_out=tmp_path / "snap.jpg")
    assert res_mat["ok"] is False
    assert starts == []

    # 4. Stale camera snapshot is detected cleanly
    state["filament_type"] = ["PLA", "PETG", "PLA", "PLA"]
    state["cam_age_sec"] = 300
    snap_stale = be.snapshot(out_path=tmp_path / "stale.jpg")
    assert snap_stale["ok"] is False
    assert snap_stale["fresh"] is False

    # 5. All gates green + AVVIA STAMPA succeeds
    state["cam_age_sec"] = 2
    res_ok = be.start_print("part.gcode", "AVVIA STAMPA", local_file=gcode, snapshot_out=tmp_path / "fresh.jpg")
    assert res_ok["ok"] is True
    assert len(starts) == 1
    assert (tmp_path / "fresh.jpg").is_file()

    # 6. START PRINT also accepted
    res_ok_en = be.start_print("part.gcode", "START PRINT", local_file=gcode, snapshot_out=tmp_path / "fresh2.jpg")
    assert res_ok_en["ok"] is True
    assert len(starts) == 2
