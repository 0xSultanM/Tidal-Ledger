#!/usr/bin/env bash
# WP-0.5 — full Django test suite at -v 2.
#
# Usage:
#   bash scripts/test.sh            # every app
#   bash scripts/test.sh inventory  # one app label (forwarded to manage.py test)
#   bash scripts/test.sh core.tests.test_smoke
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="${PYTHON:-$ROOT/.venv/bin/python}"
if [ ! -x "$PY" ]; then
  echo "ERROR: Python interpreter not found at $PY" >&2
  exit 1
fi

# "$@" expands safely to nothing when no arguments are given (bash 3.2-safe).
# WP-5.3: config.settings_test swaps PBKDF2 for a fast hasher and pins the
# locmem e-mail backend; production settings are unchanged.
exec "$PY" manage.py test --settings=config.settings_test "$@" -v 2