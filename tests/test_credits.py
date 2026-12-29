"""Needs a migrated database: DATABASE_OWNER_URL, DATABASE_URL, WORKER_DATABASE_URL."""
import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

OWNER, API, WORKER = (os.environ[v] for v in ("DATABASE_OWNER_URL", "DATABASE_URL", "WORKER_DATABASE_URL"))


def run(url, sql, params=(), uid=None):
    with psycopg.connect(url) as conn:
        if uid:
            conn.execute("SELECT set_config('app.user_id', %s, true)", (str(uid),))
        return conn.execute(sql, params).fetchall()


def new_user(credits=5):
    return run(OWNER, "INSERT INTO users (email,password_hash,credits_balance) VALUES (%s,'x',%s) RETURNING id",
               (f"{uuid.uuid4().hex}@example.test", credits))[0][0]


def new_job(uid, key=None):
    return run(API, "SELECT * FROM create_job(%s,'p',%s,'r')", (uid, key or uuid.uuid4().hex), uid)[0]


def credits(uid):
    return run(OWNER, "SELECT credits_balance, credits_reserved FROM users WHERE id=%s", (uid,))[0]


def claim(job, lease=30):
    token = uuid.uuid4()
    return token, run(WORKER, "SELECT * FROM claim_job(%s,%s,%s,3)", (job, token, lease))


def test_reserve_then_charge_once():
    uid = new_user()
    job, _ = new_job(uid)
    assert credits(uid) == (5, 1)
    token, rows = claim(job)
    assert rows
    assert run(WORKER, "SELECT complete_job(%s,%s,'ok')", (job, token))[0][0] is True
    assert run(WORKER, "SELECT complete_job(%s,%s,'ok')", (job, token))[0][0] is False
    assert credits(uid) == (4, 0)


def test_failure_releases_without_charge():
    uid = new_user()
    job, _ = new_job(uid)
    claim(job)
    assert run(WORKER, "SELECT fail_job(%s,'boom')", (job,))[0][0] is True
    assert run(WORKER, "SELECT fail_job(%s,'boom')", (job,))[0][0] is False
    assert credits(uid) == (5, 0)


def test_duplicate_delivery_cannot_claim():
    job, _ = new_job(new_user())
    assert claim(job)[1]
    assert claim(job)[1] == []


def test_stale_worker_cannot_charge():
    uid = new_user()
    job, _ = new_job(uid)
    old, _rows = claim(job, lease=0)
    new, rows = claim(job)
    assert rows
    assert run(WORKER, "SELECT complete_job(%s,%s,'late')", (job, old))[0][0] is False
    assert run(WORKER, "SELECT complete_job(%s,%s,'ok')", (job, new))[0][0] is True
    assert credits(uid) == (4, 0)


def test_same_idempotency_key_reserves_once():
    uid = new_user()
    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(lambda _: new_job(uid, "same-key"), range(8)))
    assert len({r[0] for r in results}) == 1
    assert sum(r[1] for r in results) == 1
    assert credits(uid) == (5, 1)


def test_concurrent_requests_cannot_overspend():
    uid = new_user(credits=3)

    def attempt(_):
        try:
            new_job(uid)
            return 1
        except psycopg.errors.RaiseException:
            return 0

    with ThreadPoolExecutor(10) as ex:
        assert sum(ex.map(attempt, range(10))) == 3
    assert credits(uid) == (3, 3)


def test_rls_hides_other_users_rows():
    a, b = new_user(), new_user()
    job, _ = new_job(a)
    assert run(API, "SELECT id FROM jobs WHERE id=%s", (job,), uid=b) == []
    assert run(API, "SELECT id FROM users", uid=b) == [(b,)]
    assert run(API, "SELECT id FROM jobs") == []  # no user context -> nothing


@pytest.mark.parametrize("url,sql", [
    (API, "UPDATE users SET credits_balance=9999"),
    (API, "DELETE FROM jobs"),
    (API, "SELECT password_hash FROM users"),
    (API, "SELECT complete_job(gen_random_uuid(), gen_random_uuid(), 'x')"),
    (WORKER, "SELECT * FROM users"),
])
def test_least_privilege(url, sql):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        run(url, sql)
