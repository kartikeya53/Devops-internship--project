#!/usr/bin/env bash
# TEST ENVIRONMENT ONLY: wipes jobs and restores demo credits (with matching ledger grants).
set -euo pipefail
psql "$DATABASE_OWNER_URL" -q <<'SQL'
TRUNCATE credit_ledger, jobs;
UPDATE users SET credits_reserved=0, credits_balance=100;
INSERT INTO credit_ledger (user_id, kind, amount) SELECT id, 'grant', 100 FROM users;
SQL
redis-cli flushdb >/dev/null
