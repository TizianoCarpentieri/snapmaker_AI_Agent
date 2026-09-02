#!/usr/bin/env bash
# Thin wrapper. Real installer is scripts/bootstrap.py (macOS + Windows).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if ! command -v uv >/dev/null 2>&1; then
  echo "==> Installing uv"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 is required to run scripts/bootstrap.py" >&2
  exit 1
fi

exec python3 "$ROOT/scripts/bootstrap.py" "$@"
