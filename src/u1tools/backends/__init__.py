from __future__ import annotations

from u1tools.backends.base import ACCEPTED_START_PHRASES, PrinterBackend
from u1tools.backends.moonraker import MoonrakerGenericBackend
from u1tools.backends.moonraker_u1 import MoonrakerU1Backend
from u1tools.backends.none_backend import NoneBackend
from u1tools.profile import PrinterProfile, load_profile


def get_backend(profile: PrinterProfile | None = None) -> PrinterBackend:
    if profile is None:
        profile, _, _ = load_profile()
    btype = str(profile.backend.get("type") or "none").strip()
    if btype == "moonraker-u1":
        return MoonrakerU1Backend(profile)
    if btype == "moonraker-generic":
        return MoonrakerGenericBackend(profile)
    return NoneBackend(profile)


__all__ = [
    "ACCEPTED_START_PHRASES",
    "MoonrakerGenericBackend",
    "MoonrakerU1Backend",
    "NoneBackend",
    "PrinterBackend",
    "get_backend",
]
