from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from u1tools.profile import PrinterProfile

ACCEPTED_START_PHRASES = ("START PRINT", "AVVIA STAMPA")
IDLE_PRINT_STATES = ("standby", "complete", "cancelled", "ready")


def autonomy_gate(profile: PrinterProfile, required_level: int, action: str) -> dict[str, Any] | None:
    """Return a structured refusal payload if current autonomy_level is below required_level."""
    if profile.autonomy_level >= required_level:
        return None
    level_names = {
        0: "Livello 0 (solo .3mf / Slicer-First)",
        1: "Livello 1 (slice + upload senza avvio)",
        2: "Livello 2 (stampa guidata con Safety Gate)",
    }
    return {
        "ok": False,
        "tool": f"u1-{action}",
        "error": (
            f"Action '{action}' blocked by autonomy level: active level is "
            f"{profile.autonomy_level} ({level_names.get(profile.autonomy_level)}), "
            f"requires >= {required_level} ({level_names.get(required_level)})."
        ),
        "autonomy_level": profile.autonomy_level,
        "required_level": required_level,
        "hint": (
            f"Opt in explicitly before retrying: "
            f"`python scripts/u1 profile set --autonomy {required_level}`."
        ),
    }


class PrinterBackend(ABC):
    def __init__(self, profile: PrinterProfile) -> None:
        self.profile = profile

    @property
    @abstractmethod
    def backend_type(self) -> str: ...

    @abstractmethod
    def status(self) -> dict[str, Any]: ...

    @abstractmethod
    def list_files(self) -> dict[str, Any]: ...

    @abstractmethod
    def snapshot(self, out_path: Path | None = None) -> dict[str, Any]: ...

    @abstractmethod
    def upload(self, path: Path, *, print_started: bool = False) -> dict[str, Any]: ...

    @abstractmethod
    def preflight(
        self,
        filename: str | None = None,
        *,
        local_file: Path | None = None,
        snapshot_out: Path | None = None,
    ) -> dict[str, Any]: ...

    @abstractmethod
    def start_print(
        self,
        filename: str,
        confirm: str,
        *,
        local_file: Path | None = None,
        snapshot_out: Path | None = None,
    ) -> dict[str, Any]: ...
