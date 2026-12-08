#!/usr/bin/env bash
# WP-0.5 — one-command verification gate (03 §2.7).
#
# Runs, in order: system check -> migrate (normal dev db) -> seed_demo minimal
# -> migration drift check -> full test suite -> CSS/JS guard.
# Does NOT rebuild db.sqlite3: `migrate` is idempotent and preserves dev rows.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="${PYTHON:-$ROOT/.venv/bin/python}"
if [ ! -x "$PY" ]; then
  echo "ERROR: Python interpreter not found at $PY" >&2
  echo "Create the venv first: python3.13 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

section() {
  printf '\n=== %s ===\n' "$*"
}

section "Django system check"
"$PY" manage.py check

section "Apply migrations (dev db)"
"$PY" manage.py migrate --noinput

section "Seed demo data (scale=minimal)"
# seed_demo is created by WP-0.6 in the same wave; tolerate its absence so the
# rest of the gate stays runnable while lanes merge.
if "$PY" manage.py help seed_demo >/dev/null 2>&1; then
  "$PY" manage.py seed_demo --scale minimal
else
  echo "WARNING: manage.py seed_demo is not available yet (WP-0.6); continuing." >&2
fi

section "Migration drift check"
"$PY" manage.py makemigrations --check --dry-run

section "Full test suite"
# WP-5.3: fast hashers + locmem e-mail for the suite (production settings
# remain the default for `runserver` and deploys).
"$PY" manage.py test --settings=config.settings_test

section "CSS / JS guard"
bash "$ROOT/scripts/css-check.sh"

printf '\nVERIFY OK\n'