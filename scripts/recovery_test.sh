#!/usr/bin/env bash
# LOCAL TEST ONLY: kill the worker mid-job, restart it, check the job finishes and is charged once.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; source "$1"; set +a
RUN=${RUN_DIR:-/tmp/genqueue}
api=http://127.0.0.1:8000
tok=$(curl -s $api/api/login -H 'content-type: application/json' -d "{\"email\":\"user5@example.test\",\"password\":\"$SEED_PASSWORD\"}" | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')
job=$(curl -s $api/api/generate -H "authorization: Bearer $tok" -H 'content-type: application/json' -d '{"prompt":"recovery"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["job_id"])')
sleep 5; echo "$(date +%T) job $job running; killing worker"
kill -9 "$(cat $RUN/worker.pid)"; sleep 2
SERVICE=worker nohup "${VENV:-.venv}/bin/celery" -A app.tasks worker --pool threads --concurrency 64 --loglevel WARNING >>"$RUN/worker.log" 2>&1 &
echo $! > $RUN/worker.pid; echo "$(date +%T) worker restarted"
for _ in $(seq 60); do
  s=$(psql "$DATABASE_OWNER_URL" -Atc "select status from jobs where id='$job'")
  [[ $s == succeeded || $s == failed ]] && break; sleep 5
done
echo "$(date +%T) final"
psql "$DATABASE_OWNER_URL" -c "select status,attempts from jobs where id='$job'" -c "select kind,amount from credit_ledger where job_id='$job' order by id"
