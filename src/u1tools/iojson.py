from __future__ import annotations

import json
import sys
from typing import Any


def emit(payload: dict[str, Any], *, exit_code: int | None = None) -> int:
    """Write one JSON object to stdout. Human diagnostics belong on stderr."""
    sys.stdout.write(json.dumps(payload, indent=2, default=str))
    sys.stdout.write("\n")
    sys.stdout.flush()
    if exit_code is None:
        exit_code = 0 if payload.get("ok", False) else 1
    return exit_code
