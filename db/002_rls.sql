-- Least privilege. app_api can only read the caller's own rows and create jobs.
-- app_worker can only move jobs through the state machine. Neither can UPDATE credits.
-- Passwords are set by scripts/migrate.py from the environment.
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='app_api')    THEN CREATE ROLE app_api LOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='app_worker') THEN CREATE ROLE app_worker LOGIN; END IF;
END $$;

ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE credit_ledger ENABLE ROW LEVEL SECURITY;

CREATE FUNCTION current_uid() RETURNS bigint LANGUAGE sql STABLE AS
$$ SELECT nullif(current_setting('app.user_id', true), '')::bigint $$;

CREATE POLICY own_user   ON users         FOR SELECT TO app_api USING (id = current_uid());
CREATE POLICY own_jobs   ON jobs          FOR SELECT TO app_api USING (user_id = current_uid());
CREATE POLICY own_ledger ON credit_ledger FOR SELECT TO app_api USING (user_id = current_uid());

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC;

GRANT SELECT (id, email, role, credits_balance, credits_reserved) ON users TO app_api;
GRANT SELECT ON jobs, credit_ledger TO app_api;
GRANT EXECUTE ON FUNCTION current_uid(), find_login(text),
      create_job(bigint,text,text,text,int) TO app_api;
GRANT EXECUTE ON FUNCTION claim_job(uuid,uuid,int,int), heartbeat_job(uuid,uuid,int),
      complete_job(uuid,uuid,text), retry_job(uuid,uuid,text), fail_job(uuid,text) TO app_worker;
