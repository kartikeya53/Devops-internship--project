#!/usr/bin/env bash
# Run the stack as native processes (no Docker). Used for the measured tests.
# Needs: postgresql 16, redis, python venv in $VENV. Usage: scripts/local_up.sh [env-file]
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; source "${1:-.env.local}"; set +a
VENV=${VENV:-.venv}; RUN=${RUN_DIR:-/tmp/genqueue}; mkdir -p "$RUN"
redis-cli ping >/dev/null 2>&1 || redis-server --daemonize yes --save '' >/dev/null
sleep 1
"$VENV/bin/python" scripts/migrate.py
start() { local name=$1; shift; SERVICE=$name nohup "$@" >"$RUN/$name.log" 2>&1 & echo $! >"$RUN/$name.pid"; }
start api    "$VENV/bin/uvicorn" app.main:app --host 127.0.0.1 --port 8000 --no-access-log
start worker "$VENV/bin/celery" -A app.tasks worker --pool threads --concurrency "${WORKER_CONCURRENCY:-64}" --loglevel WARNING
start ops    "$VENV/bin/python" -m app.ops
sleep 3; curl -fsS http://127.0.0.1:8000/healthz; echo
