#!/usr/bin/env bash
# Usage: loadtest/run.sh <label> <duration>   (stack already running)
set -euo pipefail
cd "$(dirname "$0")/.."
out=docs/evidence/load-$1; mkdir -p "$out"
( echo "t,queue_length,running,succeeded,oldest_queued_s"; start=$(date +%s)
  while true; do
    m=$(curl -s 127.0.0.1:9101/metrics)
    v() { echo "$m" | awk -v k="$1" '$1==k{print $2}'; }
    echo "$(( $(date +%s)-start )),$(v genqueue_queue_length),$(v 'genqueue_jobs{status="running"}'),$(v 'genqueue_jobs{status="succeeded"}'),$(v genqueue_oldest_queued_seconds)"
    sleep 5
  done ) > "$out/queue.csv" &
sampler=$!
"${VENV:-.venv}/bin/locust" -f loadtest/locustfile.py --headless -u 50 -r 50 -t "$2" --stop-timeout 0 \
  --host http://127.0.0.1:8000 --csv "$out/locust" --only-summary 2>&1 | tee "$out/summary.txt" || true
kill $sampler
