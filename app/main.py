"""HTTP API."""
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import jwt
import redis
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from psycopg import errors
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field

from app.common import check_password, env, get_logger, hash_password
from app.tasks import REDIS_URL, generate

log = get_logger()
SECRET = env("JWT_SECRET")
if len(SECRET) < 32:
    raise RuntimeError("JWT_SECRET must be at least 32 characters")
RATE_LIMITS = os.environ.get("RATE_LIMITS", "on") == "on"
LIMITS = {"login": int(os.environ.get("LIMIT_LOGIN", "10")),
          "generate": int(os.environ.get("LIMIT_GENERATE", "20")),
          "read": int(os.environ.get("LIMIT_READ", "120"))}

REQUESTS = Counter("http_requests_total", "Requests", ["method", "route", "status"])
LATENCY = Histogram("http_request_duration_seconds", "Latency", ["route"],
                    buckets=(.005, .01, .025, .05, .1, .25, .5, 1, 2.5, 5, 10))
AUTH_FAILURES = Counter("genqueue_auth_failures_total", "Failed logins and bad tokens")
THROTTLED = Counter("genqueue_rate_limited_total", "Requests rejected by rate limit", ["scope"])

pool = ConnectionPool(env("DATABASE_URL"), min_size=2,
                      max_size=int(os.environ.get("DB_POOL_SIZE", "10")),
                      open=False, kwargs={"row_factory": dict_row})
cache = redis.Redis.from_url(REDIS_URL)
DUMMY_HASH = hash_password(uuid.uuid4().hex)


@asynccontextmanager
async def lifespan(_app):
    pool.open()
    yield
    pool.close()


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.middleware("http")
async def observe(request: Request, call_next):
    given = request.headers.get("x-request-id", "")
    rid = given if 8 <= len(given) <= 64 and given.replace("-", "").isalnum() else uuid.uuid4().hex
    request.state.request_id = rid
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        log.exception("unhandled error", extra={"request_id": rid})
        response = JSONResponse({"detail": "internal error", "request_id": rid}, 500)
    elapsed = time.perf_counter() - start
    route = request.scope.get("route")
    route = route.path if route else "unmatched"
    REQUESTS.labels(request.method, route, response.status_code).inc()
    LATENCY.labels(route).observe(elapsed)
    response.headers["x-request-id"] = rid
    response.headers["x-content-type-options"] = "nosniff"
    response.headers["x-frame-options"] = "DENY"
    response.headers["content-security-policy"] = "default-src 'self'"
    if route != "/metrics":
        log.info("request", extra={"request_id": rid, "method": request.method, "path": request.url.path,
                                   "status": response.status_code, "duration_ms": round(elapsed * 1000, 1)})
    return response


def limit(scope, key):
    if not RATE_LIMITS:
        return
    bucket = f"rl:{scope}:{key}:{int(time.time() // 60)}"
    count, _ = cache.pipeline().incr(bucket).expire(bucket, 120).execute()
    if count > LIMITS[scope]:
        THROTTLED.labels(scope).inc()
        raise HTTPException(429, "rate limit exceeded", headers={"retry-after": "60"})


def current_user(authorization: str = Header("")):
    try:
        scheme, token = authorization.split(" ", 1)
        if scheme.lower() != "bearer":
            raise ValueError
        claims = jwt.decode(token, SECRET, algorithms=["HS256"], options={"require": ["exp", "sub"]})
        return {"id": int(claims["sub"])}
    except (ValueError, jwt.PyJWTError):
        AUTH_FAILURES.inc()
        raise HTTPException(401, "not authenticated") from None


def query(user_id, sql, params=()):
    """Every query runs with app.user_id set, so RLS applies."""
    with pool.connection() as conn, conn.transaction():
        conn.execute("SELECT set_config('app.user_id', %s, true)", (str(user_id),))
        return conn.execute(sql, params).fetchall()


class Login(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class Generate(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)


@app.post("/api/login")
def login(body: Login, request: Request):
    limit("login", request.client.host)
    with pool.connection() as conn:
        row = conn.execute("SELECT * FROM find_login(%s)", (body.email,)).fetchone()
    ok = check_password(body.password, row["password_hash"] if row else DUMMY_HASH)
    if not (row and ok):
        AUTH_FAILURES.inc()
        log.warning("login failed", extra={"request_id": request.state.request_id})
        raise HTTPException(401, "invalid credentials")
    token = jwt.encode({"sub": str(row["id"]), "exp": int(time.time()) + 3600},
                       SECRET, algorithm="HS256")
    return {"token": token}


@app.post("/api/generate", status_code=202)
def create(body: Generate, request: Request, user=Depends(current_user),
           idempotency_key: str | None = Header(None, max_length=100)):
    limit("generate", user["id"])
    rid = request.state.request_id
    try:
        row = query(user["id"], "SELECT * FROM create_job(%s,%s,%s,%s)",
                    (user["id"], body.prompt, idempotency_key or uuid.uuid4().hex, rid))[0]
    except errors.RaiseException as exc:
        if "insufficient_credits" in str(exc):
            raise HTTPException(402, "insufficient credits") from None
        raise
    job_id = str(row["job_id"])
    if row["created"]:
        try:
            generate.delay(job_id)
        except Exception as exc:  # job is durable; the reconciler will publish it
            log.error("enqueue failed", extra={"job_id": job_id, "request_id": rid, "error": str(exc)})
    log.info("job accepted", extra={"job_id": job_id, "request_id": rid, "user_id": user["id"]})
    return {"job_id": job_id, "duplicate": not row["created"]}


ONE_JOB = "SELECT id, status, attempts, result, error, created_at, finished_at FROM jobs WHERE id=%s"
MY_JOBS = ("SELECT id, status, attempts, result, error, created_at, finished_at "
           "FROM jobs ORDER BY created_at DESC LIMIT %s")


@app.get("/api/jobs/{job_id}")
def get_job(job_id: uuid.UUID, user=Depends(current_user)):
    limit("read", user["id"])
    # Ownership is enforced by RLS (db/002_rls.sql). Another user's job is a 404.
    rows = query(user["id"], ONE_JOB, (job_id,))
    if not rows:
        raise HTTPException(404, "job not found")
    return rows[0]


@app.get("/api/jobs")
def list_jobs(user=Depends(current_user), size: int = Query(20, ge=1, le=50)):
    limit("read", user["id"])
    return query(user["id"], MY_JOBS, (size,))


@app.get("/api/me")
def me(user=Depends(current_user)):
    limit("read", user["id"])
    rows = query(user["id"], "SELECT email, role, credits_balance, credits_reserved FROM users WHERE id=%s",
                 (user["id"],))
    if not rows:
        raise HTTPException(401, "not authenticated")
    return rows[0]


@app.get("/api/admin/stats")
def admin_stats(request: Request, user=Depends(current_user)):
    limit("read", user["id"])
    ctx = {"request_id": request.state.request_id, "user_id": user["id"]}
    try:
        rows = query(user["id"], "SELECT * FROM admin_job_stats()")
    except errors.InsufficientPrivilege:
        AUTH_FAILURES.inc()
        log.warning("admin access denied", extra=ctx)
        raise HTTPException(403, "forbidden") from None
    log.info("admin stats viewed", extra=ctx)
    return rows


@app.get("/healthz")
def health():
    with pool.connection() as conn:
        conn.execute("SELECT 1")
    cache.ping()
    return {"ok": True}


@app.get("/metrics")
def metrics():
    # Blocked at the edge (edge/nginx.conf); scraped over the private network only.
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


STATIC = Path(__file__).parent / "static"


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/app.js")
def script():
    return FileResponse(STATIC / "app.js", media_type="text/javascript")
