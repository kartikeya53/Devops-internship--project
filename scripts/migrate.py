"""Apply db/*.sql once each, set role passwords and seed demo users. All secrets come from env."""
import os
import sys
from pathlib import Path

import psycopg
from psycopg import sql

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.common import env, hash_password  # noqa: E402

SKIP = os.environ.get("SKIP_MIGRATIONS", "").split(",")

with psycopg.connect(env("DATABASE_OWNER_URL"), autocommit=True) as conn:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY)")
    for path in sorted((Path(__file__).resolve().parents[1] / "db").glob("*.sql")):
        if path.name in SKIP or conn.execute("SELECT 1 FROM schema_migrations WHERE name=%s", (path.name,)).fetchone():
            continue
        with conn.transaction():
            conn.execute(path.read_text())
            conn.execute("INSERT INTO schema_migrations VALUES (%s)", (path.name,))
        print("applied", path.name)

    for role, var in (("app_api", "API_DB_PASSWORD"), ("app_worker", "WORKER_DB_PASSWORD")):
        if conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone():
            conn.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role), sql.Literal(env(var))))

    count = int(os.environ.get("SEED_USERS", "0"))
    if count:
        pw = hash_password(env("SEED_PASSWORD"))
        for i in range(1, count + 1):
            row = conn.execute(
                """INSERT INTO users (email,password_hash,credits_balance) VALUES (%s,%s,100)
                   ON CONFLICT (email) DO NOTHING RETURNING id""", (f"user{i}@example.test", pw)).fetchone()
            if row:
                conn.execute("INSERT INTO credit_ledger (user_id,kind,amount) VALUES (%s,'grant',100)", (row[0],))
        print("seeded", count, "users")
