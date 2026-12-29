#!/bin/sh
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
if [ -d .venv ]; then
    PATH="$PWD/.venv/bin:$PATH"
    export PATH
elif [ -f uv.lock ] && [ -z "${VIRTUAL_ENV:-}" ] && command -v uv >/dev/null 2>&1; then
    # A fresh checkout: run in a throwaway environment built from uv.lock.
    exec uv run --isolated --locked --extra dev --extra images scripts/check.sh "$@"
fi
python -m ruff check .
python -m ruff format --check .
python -m mypy
python -m pytest "$@"
