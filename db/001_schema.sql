-- Postgres is the source of truth. Redis only carries job ids.
CREATE TABLE users (
  id               bigserial PRIMARY KEY,
  email            text UNIQUE NOT NULL,
  password_hash    text NOT NULL,
  role             text NOT NULL DEFAULT 'user' CHECK (role IN ('user','admin')),
  credits_balance  int  NOT NULL DEFAULT 0 CHECK (credits_balance >= 0),
  credits_reserved int  NOT NULL DEFAULT 0 CHECK (credits_reserved >= 0),
  CHECK (credits_reserved <= credits_balance)
);

CREATE TABLE jobs (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id         bigint NOT NULL REFERENCES users(id),
  prompt          text NOT NULL,
  status          text NOT NULL DEFAULT 'queued'
                  CHECK (status IN ('queued','running','succeeded','failed')),
  cost            int  NOT NULL DEFAULT 1 CHECK (cost > 0),
  attempts        int  NOT NULL DEFAULT 0,
  idempotency_key text NOT NULL,
  request_id      text,
  lease_token     uuid,
  lease_until     timestamptz,
  result          text,
  error           text,
  created_at      timestamptz NOT NULL DEFAULT now(),
  enqueued_at     timestamptz NOT NULL DEFAULT now(),
  finished_at     timestamptz,
  UNIQUE (user_id, idempotency_key)
);
CREATE INDEX jobs_open_idx ON jobs (status, created_at) WHERE status IN ('queued','running');
CREATE INDEX jobs_user_idx ON jobs (user_id, created_at DESC);

-- UNIQUE(job_id, kind) is the last line of defence against double charging.
CREATE TABLE credit_ledger (
  id         bigserial PRIMARY KEY,
  user_id    bigint NOT NULL REFERENCES users(id),
  job_id     uuid REFERENCES jobs(id),
  kind       text NOT NULL CHECK (kind IN ('grant','reserve','capture','release')),
  amount     int  NOT NULL CHECK (amount > 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (job_id, kind)
);
-- a job may be captured or released, never both
CREATE UNIQUE INDEX ledger_one_settlement ON credit_ledger (job_id) WHERE kind IN ('capture','release');

-- Create job + reserve credit in one transaction. Returns (job_id, created).
CREATE FUNCTION create_job(p_user bigint, p_prompt text, p_key text, p_request text, p_cost int DEFAULT 1)
RETURNS TABLE (job_id uuid, created boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE v_id uuid;
BEGIN
  -- serialises concurrent requests of the same user
  PERFORM 1 FROM users WHERE id = p_user FOR UPDATE;
  SELECT id INTO v_id FROM jobs WHERE user_id = p_user AND idempotency_key = p_key;
  IF FOUND THEN RETURN QUERY SELECT v_id, false; RETURN; END IF;

  UPDATE users SET credits_reserved = credits_reserved + p_cost
   WHERE id = p_user AND credits_balance - credits_reserved >= p_cost;
  IF NOT FOUND THEN RAISE EXCEPTION 'insufficient_credits'; END IF;

  INSERT INTO jobs (user_id, prompt, idempotency_key, request_id, cost)
  VALUES (p_user, p_prompt, p_key, p_request, p_cost) RETURNING id INTO v_id;
  INSERT INTO credit_ledger (user_id, job_id, kind, amount) VALUES (p_user, v_id, 'reserve', p_cost);
  RETURN QUERY SELECT v_id, true;
END $$;

-- Only one worker can hold a job. Duplicate deliveries get no row.
CREATE FUNCTION claim_job(p_job uuid, p_token uuid, p_lease_s int, p_max int)
RETURNS TABLE (user_id bigint, attempts int, request_id text)
LANGUAGE sql SECURITY DEFINER SET search_path = public AS $$
  UPDATE jobs j SET status='running', attempts=j.attempts+1, lease_token=p_token,
         lease_until=now()+make_interval(secs => p_lease_s)
   WHERE j.id=p_job AND j.attempts < p_max
     AND (j.status='queued' OR (j.status='running' AND j.lease_until < now()))
  RETURNING j.user_id, j.attempts, j.request_id;
$$;

CREATE FUNCTION heartbeat_job(p_job uuid, p_token uuid, p_lease_s int) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
  UPDATE jobs SET lease_until=now()+make_interval(secs => p_lease_s)
   WHERE id=p_job AND lease_token=p_token AND status='running';
  RETURN FOUND;
END $$;

-- Charge only on success. A stale worker (wrong token) changes nothing.
CREATE FUNCTION complete_job(p_job uuid, p_token uuid, p_result text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE v jobs%ROWTYPE;
BEGIN
  UPDATE jobs SET status='succeeded', result=p_result, error=NULL, finished_at=now(), lease_token=NULL
   WHERE id=p_job AND lease_token=p_token AND status='running' RETURNING * INTO v;
  IF NOT FOUND THEN RETURN false; END IF;
  INSERT INTO credit_ledger (user_id, job_id, kind, amount) VALUES (v.user_id, v.id, 'capture', v.cost);
  UPDATE users SET credits_balance=credits_balance-v.cost, credits_reserved=credits_reserved-v.cost
   WHERE id=v.user_id;
  RETURN true;
END $$;

-- Terminal failure: give the reservation back, exactly once.
CREATE FUNCTION fail_job(p_job uuid, p_error text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE v jobs%ROWTYPE;
BEGIN
  UPDATE jobs SET status='failed', error=p_error, finished_at=now(), lease_token=NULL
   WHERE id=p_job AND status IN ('queued','running') RETURNING * INTO v;
  IF NOT FOUND THEN RETURN false; END IF;
  INSERT INTO credit_ledger (user_id, job_id, kind, amount) VALUES (v.user_id, v.id, 'release', v.cost);
  UPDATE users SET credits_reserved=credits_reserved-v.cost WHERE id=v.user_id;
  RETURN true;
END $$;

CREATE FUNCTION retry_job(p_job uuid, p_token uuid, p_error text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
  UPDATE jobs SET status='queued', error=p_error, lease_token=NULL, enqueued_at=now()
   WHERE id=p_job AND lease_token=p_token AND status='running';
  RETURN FOUND;
END $$;

CREATE FUNCTION find_login(p_email text)
RETURNS TABLE (id bigint, password_hash text, role text)
LANGUAGE sql SECURITY DEFINER SET search_path = public AS
$$ SELECT id, password_hash, role FROM users WHERE email = p_email $$;
