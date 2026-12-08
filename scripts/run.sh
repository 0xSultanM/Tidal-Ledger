#!/usr/bin/env bash
# WP-0.5 — start the dev server and (when available) the background worker.
#
# Two processes, per 01 §2.5: `runserver` + `runworker`. Both PIDs are printed
# and both are killed when this script exits, so it is safe to use as a
# Playwright `webServer` command (single foreground process, clean teardown).
#
# runworker lands in WP-3.8; until then the script warns and starts the server
# only, so the harness is usable from W2 onward.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="${PYTHON:-$ROOT/.venv/bin/python}"
if [ ! -x "$PY" ]; then
  echo "ERROR: Python interpreter not found at $PY" >&2
  exit 1
fi

SERVER_PID=""
WORKER_PID=""

cleanup() {
  local code=$?
  trap - EXIT INT TERM
  for pid in "$WORKER_PID" "$SERVER_PID"; do
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
    fi
  done
  wait 2>/dev/null || true
  exit "$code"
}
trap cleanup EXIT INT TERM

# --noreload keeps exactly one server process so the printed PID is honest.
"$PY" manage.py runserver 127.0.0.1:8000 --noreload &
SERVER_PID=$!

if "$PY" manage.py help runworker >/dev/null 2>&1; then
  "$PY" manage.py runworker &
  WORKER_PID=$!
else
  echo "WARNING: manage.py runworker is not available yet (WP-3.8); server only." >&2
fi

echo "runserver PID: $SERVER_PID"
if [ -n "$WORKER_PID" ]; then
  echo "runworker PID: $WORKER_PID"
fi

# Stay in the foreground until the server exits; the trap tears down the worker.
wait "$SERVER_PID"