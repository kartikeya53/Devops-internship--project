"""Celery worker. Messages carry only the job id; all state lives in Postgres."""
import os
import random
import threading
import time
import uuid

import psycopg
import redis
from celery import Celery
from celery.signals import worker_ready

from app.common import env, get_logger

log = get_logger()
REDIS_URL = env("REDIS_URL", "redis://localhost:6379/0")
MAX_ATTEMPTS = int(os.environ.get("MAX_ATTEMPTS", "3"))
LEASE_S = int(os.environ.get("LEASE_SECONDS", "30"))
SIM_MIN = float(os.environ.get("SIM_MIN_SECONDS", "30"))
SIM_MAX = float(os.environ.get("SIM_MAX_SECONDS", "90"))

celery = Celery("genqueue", broker=REDIS_URL)
celery.conf.update(
    task_acks_late=True,                 # message stays until the task finishes
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_ignore_result=True,
    broker_transport_options={"visibility_timeout": 600},
    broker_connection_retry_on_startup=True,
    worker_hijack_root_logger=False,
)


class TransientError(Exception):
    pass


def db(sql, params):
    with psycopg.connect(env("WORKER_DATABASE_URL"), autocommit=True) as conn:
        return conn.execute(sql, params).fetchone()


@worker_ready.connect
def start_heartbeat(**_):
    """Liveness key in Redis; the ops exporter turns it into a metric."""
    def beat():
        client = redis.Redis.from_url(REDIS_URL)
        while True:
            try:
                client.set(f"worker:alive:{os.getpid()}", 1, ex=15)
            except redis.RedisError as exc:
                log.warning("heartbeat failed", extra={"error": str(exc)})
            time.sleep(5)
    threading.Thread(target=beat, daemon=True).start()


def simulate_generation(job_id, token):
    """Stands in for the model call. FAIL_RATE (or the flag file) injects failures."""
    remaining = random.uniform(SIM_MIN, SIM_MAX)
    while remaining > 0:
        step = min(remaining, LEASE_S / 3)
        time.sleep(step)
        remaining -= step
        if not db("SELECT heartbeat_job(%s,%s,%s)", (job_id, token, LEASE_S))[0]:
            raise TransientError("lease lost")
    rate = float(os.environ.get("FAIL_RATE", "0"))
    flag = os.environ.get("FAIL_FLAG_FILE")
    if flag and os.path.exists(flag):
        rate = 1.0
    if random.random() < rate:
        raise TransientError("generation backend error")
    return f"generated-output-for-{job_id}"


@celery.task(name="generate", bind=True)
def generate(self, job_id):
    token = str(uuid.uuid4())
    row = db("SELECT * FROM claim_job(%s,%s,%s,%s)", (job_id, token, LEASE_S, MAX_ATTEMPTS))
    if row is None:
        log.info("skip: not claimable", extra={"job_id": job_id})
        return
    user_id, attempt, request_id = row
    ctx = {"job_id": job_id, "user_id": user_id, "request_id": request_id, "attempt": attempt}
    log.info("job started", extra=ctx)
    try:
        result = simulate_generation(job_id, token)
        charged = db("SELECT complete_job(%s,%s,%s)", (job_id, token, result))[0]
        log.info("job succeeded" if charged else "stale result dropped", extra=ctx)
    except Exception as exc:  # any failure must end in retry or release
        ctx["error"] = str(exc)
        if attempt < MAX_ATTEMPTS:
            if db("SELECT retry_job(%s,%s,%s)", (job_id, token, str(exc)))[0]:
                log.warning("job retry scheduled", extra=ctx)
                generate.apply_async([job_id], countdown=2 ** attempt)
        elif db("SELECT fail_job(%s,%s)", (job_id, str(exc)))[0]:
            log.error("job failed, credit released", extra=ctx)
