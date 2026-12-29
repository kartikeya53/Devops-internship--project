"""Reconciler + metrics exporter. Runs as its own process with the owner DB role."""
import os
import time

import psycopg
import redis
from prometheus_client import Gauge, start_http_server

from app.common import env, get_logger
from app.tasks import MAX_ATTEMPTS, REDIS_URL, generate

log = get_logger()
QUEUE_LEN = Gauge("genqueue_queue_length", "Messages waiting in Redis")
JOBS = Gauge("genqueue_jobs", "Jobs by status", ["status"])
OLDEST = Gauge("genqueue_oldest_queued_seconds", "Age of oldest queued job")
WORKERS = Gauge("genqueue_workers_alive", "Workers with a live heartbeat")
FINISHED = Gauge("genqueue_finished_5m", "Jobs finished in the last 5 minutes", ["status"])
RETRYING = Gauge("genqueue_jobs_retrying", "Open jobs that have already had a failed attempt")
MISMATCH = Gauge("genqueue_credit_mismatch_users", "Users whose reserved credits disagree with open jobs")
RECONCILED = Gauge("genqueue_reconciled_jobs", "Jobs repaired since start", ["action"])

ABANDON_S = int(os.environ.get("ABANDON_SECONDS", "3600"))
REQUEUE_S = int(os.environ.get("REQUEUE_SECONDS", "120"))


def reconcile(conn, queue):
    """Repair jobs whose worker died or whose message was lost."""
    done = {"failed": 0, "requeued": 0}
    dead = conn.execute(
        """SELECT id::text FROM jobs WHERE
             (status='running' AND lease_until < now() AND attempts >= %s)
             OR (status IN ('queued','running') AND created_at < now() - make_interval(secs => %s))""",
        (MAX_ATTEMPTS, ABANDON_S)).fetchall()
    for (job_id,) in dead:
        if conn.execute("SELECT fail_job(%s,'abandoned: reconciled')", (job_id,)).fetchone()[0]:
            done["failed"] += 1
            log.error("reconciled: released credit", extra={"job_id": job_id})
    stuck = conn.execute(
        """UPDATE jobs SET status='queued', lease_token=NULL, enqueued_at=now()
            WHERE status='running' AND lease_until < now() RETURNING id::text""").fetchall()
    # Re-publish queued jobs only when the broker is empty, so a normal backlog is not duplicated.
    if queue.llen("celery") == 0:
        stuck += conn.execute(
            """UPDATE jobs SET enqueued_at=now() WHERE status='queued'
                 AND enqueued_at < now() - make_interval(secs => %s) RETURNING id::text""",
            (REQUEUE_S,)).fetchall()
    for (job_id,) in stuck:
        generate.delay(job_id)
        done["requeued"] += 1
        log.warning("reconciled: requeued", extra={"job_id": job_id})
    return done


def collect(conn, queue):
    QUEUE_LEN.set(queue.llen("celery"))
    WORKERS.set(len(list(queue.scan_iter("worker:alive:*"))))
    counts = dict(conn.execute("SELECT status, count(*) FROM jobs GROUP BY 1").fetchall())
    recent = dict(conn.execute(
        "SELECT status, count(*) FROM jobs WHERE finished_at > now() - interval '5 minutes' GROUP BY 1").fetchall())
    for status in ("queued", "running", "succeeded", "failed"):
        JOBS.labels(status).set(counts.get(status, 0))
    for status in ("succeeded", "failed"):
        FINISHED.labels(status).set(recent.get(status, 0))
    OLDEST.set(conn.execute(
        "SELECT coalesce(extract(epoch FROM now()-min(created_at)),0) FROM jobs WHERE status='queued'").fetchone()[0])
    RETRYING.set(conn.execute(
        "SELECT count(*) FROM jobs WHERE status IN ('queued','running') AND error IS NOT NULL").fetchone()[0])
    MISMATCH.set(conn.execute(
        """SELECT count(*) FROM users u WHERE u.credits_reserved <>
             (SELECT coalesce(sum(cost),0) FROM jobs j WHERE j.user_id=u.id
                  AND j.status IN ('queued','running'))""").fetchone()[0])


def main():
    start_http_server(int(os.environ.get("OPS_PORT", "9101")),
                      addr=os.environ.get("OPS_BIND", "127.0.0.1"))
    queue = redis.Redis.from_url(REDIS_URL)
    totals = {"failed": 0, "requeued": 0}
    while True:
        try:
            with psycopg.connect(env("DATABASE_OWNER_URL"), autocommit=True) as conn:
                for action, n in reconcile(conn, queue).items():
                    totals[action] += n
                    RECONCILED.labels(action).set(totals[action])
                collect(conn, queue)
        except (psycopg.Error, redis.RedisError) as exc:
            log.error("ops loop failed", extra={"error": str(exc)})
        time.sleep(5)


if __name__ == "__main__":
    main()
