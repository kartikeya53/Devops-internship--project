# Runbooks

## Setup and deploy
1. `cp .env.example .env`, replace all placeholders. Never commit `.env`.
2. `IMAGE_TAG=$(git rev-parse --short HEAD) docker compose up -d --build`
3. Check `curl -A check localhost:8080/healthz`, the dashboard and Prometheus targets.
4. Cloudflare (optional): `cd infra/terraform && terraform init && terraform apply` with `TF_VAR_cloudflare_api_token`
   and `TF_VAR_zone_id`.

## Rollback
1. Keep the previous image tag. Run `IMAGE_TAG=<old> docker compose up -d --no-build api worker ops`.
2. Migrations are forward only. Make schema changes backward compatible so the old image still works.
3. Jobs that were running are picked up again after their lease expires. Do not flush Redis or edit credits by hand.

## Configuration
| Variable | Meaning | Default |
|---|---|---|
| WORKER_CONCURRENCY | parallel jobs per worker | 64 |
| MAX_ATTEMPTS | tries per job | 3 |
| LEASE_SECONDS | worker lease | 30 |
| ABANDON_SECONDS | release open jobs older than this | 3600 |
| RATE_LIMITS, LIMIT_LOGIN, LIMIT_GENERATE, LIMIT_READ | per minute | on, 10, 20, 120 |
| FAIL_RATE, FAIL_FLAG_FILE | failure injection, testing only | off |

## WorkerDown
`docker compose ps worker`, `docker compose logs --tail 100 worker`, `docker compose restart worker`.

## GenerationFailures
Filter worker logs for `"level": "ERROR"` or `job retry scheduled`, group by `error`. If it started after a
deploy, roll back. If the backend is down, stop accepting new jobs by stopping the edge route to /api/generate.
Then run the affected-user report:
`psql "$DATABASE_OWNER_URL" -v from="'<start>'" -v to="'<end>'" -f scripts/reconcile_report.sql`

## Security incident response
1. **Triage:** what alert, what data or money is at risk, severity, one incident lead, start a time log.
2. **Contain:** block the source at the edge; disable the affected account; rotate JWT_SECRET (logs everyone out)
   or DB passwords if exposed; stop the affected route.
3. **Preserve evidence:** save container and edge logs, a `pg_dump`, Prometheus data and image tag before restarting.
4. **Remediate:** fix in a branch, add a test that fails without the fix, pass CI.
5. **Recover:** deploy, rerun `security/security_tests.py` on a test copy, watch alerts for 30 minutes.
6. **Communicate:** tell affected users what happened, what data or credits were involved and what was done.
   Check legal notification duties (for India, CERT-In and the DPDP Act) with the responsible person.

## Running nginx without Docker
`sudo cp edge/proxy.conf /etc/nginx/genqueue_proxy.conf && sudo nginx -c "$PWD/edge/nginx.conf"`
