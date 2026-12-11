#!/bin/sh
# The one headless end-to-end command: runs the real CLI in subprocesses against
# PDF forms generated at test time (no network, no accounts, no checked-in PDFs).
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
if [ -d .venv ]; then
    PATH="$PWD/.venv/bin:$PATH"
    export PATH
fi
exec "${PYTHON:-python}" -m pytest tests/test_e2e.py tests/test_cli.py --no-cov -q "$@"
