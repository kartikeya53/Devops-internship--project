-- Affected-user report and safety checks. Read only.
-- :from and :to bound the incident window, e.g. psql -v from="'2026-12-01 10:00+05:30'" -v to="'...'" -f this_file

\echo 1. Users with failed jobs in the window, and what they were charged
SELECT u.id, u.email, count(*) AS failed_jobs,
       coalesce(sum(l.amount),0) AS wrongly_charged
  FROM jobs j JOIN users u ON u.id=j.user_id
  LEFT JOIN credit_ledger l ON l.job_id=j.id AND l.kind='capture'
 WHERE j.status='failed' AND j.created_at BETWEEN :from AND :to
 GROUP BY u.id, u.email ORDER BY wrongly_charged DESC, failed_jobs DESC;

\echo 2. Reservations never settled (should only be open jobs)
SELECT j.id, j.user_id, j.status, j.created_at FROM jobs j
  JOIN credit_ledger r ON r.job_id=j.id AND r.kind='reserve'
 WHERE NOT EXISTS (SELECT 1 FROM credit_ledger s WHERE s.job_id=j.id AND s.kind IN ('capture','release'))
   AND j.status NOT IN ('queued','running');

\echo 3. Balance must equal grants minus captures (zero rows = consistent)
SELECT u.id, u.credits_balance,
       coalesce(sum(l.amount) FILTER (WHERE l.kind='grant'),0)
     - coalesce(sum(l.amount) FILTER (WHERE l.kind='capture'),0) AS ledger_balance
  FROM users u LEFT JOIN credit_ledger l ON l.user_id=u.id
 GROUP BY u.id
HAVING u.credits_balance <> coalesce(sum(l.amount) FILTER (WHERE l.kind='grant'),0)
     - coalesce(sum(l.amount) FILTER (WHERE l.kind='capture'),0);
