#!/usr/bin/env bash
# Cross-platform wrapper (macOS / Linux). Real installer is scripts/bootstrap.py.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"

if ! command -v uv >/dev/null 2>&1; then
  echo "==> Installing uv"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "uv installed but not found on PATH. Reopen your terminal and re-run scripts/bootstrap.sh" >&2
  exit 1
fi

# Use uv to manage Python 3.12 directly — no pre-installed system python3 required.
exec uv run --no-project --python 3.12 "$ROOT/scripts/bootstrap.py" "$@"
