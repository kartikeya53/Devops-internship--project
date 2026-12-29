# GenQueue

A small "generate" service built for the DevSecOps intern assignment. `POST /api/generate` returns a job id,
a Celery worker does a simulated 30-90 s generation, and credits are charged only if it succeeds.

![architecture](docs/diagrams/architecture.png)

## Stack
FastAPI, Celery + Redis, PostgreSQL 16 (row level security), nginx at the edge, Prometheus + Alertmanager,
Grafana (compose only), Docker Compose, GitHub Actions, Terraform for Cloudflare rules.

## Run it
    cp .env.example .env          # replace every change-me (openssl rand -hex 32)
    docker compose up -d --build
    open http://localhost:8080    # demo users: user1@example.test ... password = SEED_PASSWORD

Without Docker: see `scripts/local_up.sh` (this is how the numbers in docs/ were measured).

## API
| Method | Path | Notes |
|---|---|---|
| POST | /api/login | returns a 1 h token |
| POST | /api/generate | 202 + job_id; send `Idempotency-Key` to make retries safe |
| GET | /api/jobs/{id} | status, attempts, result; owner only |
| GET | /api/jobs | own jobs, max 50 |
| GET | /api/admin/stats | admin role, checked in the database |

## Credit handling
1. `create_job` reserves 1 credit and inserts the job in one transaction.
2. A worker claims the job with a lease token. A second delivery of the same message gets nothing.
3. Success: `complete_job` captures the credit, only if the token still matches.
4. Failure: retried after 2 s and 4 s (3 attempts), then `fail_job` releases the reservation.
5. Abandoned (worker died, message lost, older than 1 h): the `ops` reconciler requeues or releases.

`UNIQUE(job_id, kind)` on the ledger and a partial unique index make a second capture, or capture plus
release, impossible at the database level.

## Documents
- [Load test report](docs/load-test-report.md)
- [Security report and findings register](docs/security-report.md)
- [Incident postmortem](docs/postmortem.pdf)
- [Runbooks: deploy, rollback, incident response](docs/runbooks.md)
- [Monitoring](docs/monitoring.md)
- [Known limitations](docs/limitations.md)
