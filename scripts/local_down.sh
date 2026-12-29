#!/usr/bin/env bash
RUN=${RUN_DIR:-/tmp/genqueue}
for f in "$RUN"/{api,worker,ops}.pid; do [ -f "$f" ] && kill "$(cat "$f")" 2>/dev/null; rm -f "$f"; done
sleep 2
