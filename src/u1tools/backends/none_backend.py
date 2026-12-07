from __future__ import annotations

from pathlib import Path
from typing import Any

from u1tools.backends.base import PrinterBackend


class NoneBackend(PrinterBackend):
    """Slicer-First backend: zero network dependency, pure .3mf/.stl workflow."""

    @property
    def backend_type(self) -> str:
        return "none"

    def _disabled(self, tool: str) -> dict[str, Any]:
        return {
            "ok": False,
            "tool": tool,
            "backend": "none",
            "error": f"Network printer backend is disabled for '{self.profile.name}' (Slicer-First mode).",
            "hint": (
                "Export your .3mf via `u1 handoff` and open it with `u1 open`. "
                "To enable network printing (Klipper/Moonraker), run "
                "`python scripts/u1 profile set --backend moonraker-generic --host <IP> --autonomy 1`."
            ),
        }

    def status(self) -> dict[str, Any]:
        return {
            "ok": True,
            "tool": "u1-status",
            "backend": "none",
            "mode": "slicer-first",
            "connected": False,
            "printer": self.profile.name,
            "autonomy_level": self.profile.autonomy_level,
            "hint": "Slicer-First mode active. Use `u1 handoff` and `u1 open` to slice and print.",
        }

    def list_files(self) -> dict[str, Any]:
        return self._disabled("u1-files")

    def snapshot(self, out_path: Path | None = None) -> dict[str, Any]:
        return self._disabled("u1-snapshot")

    def upload(self, path: Path, *, print_started: bool = False) -> dict[str, Any]:
        return self._disabled("u1-upload")

    def preflight(
        self,
        filename: str | None = None,
        *,
        local_file: Path | None = None,
        snapshot_out: Path | None = None,
    ) -> dict[str, Any]:
        return self._disabled("u1-preflight")

    def start_print(
        self,
        filename: str,
        confirm: str,
        *,
        local_file: Path | None = None,
        snapshot_out: Path | None = None,
    ) -> dict[str, Any]:
        return self._disabled("u1-start")
