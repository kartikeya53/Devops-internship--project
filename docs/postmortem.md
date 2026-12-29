# Postmortem: users charged for generations that failed

*Blameless. The assignment describes a fictional incident; this document assumes it was "generation requests
failed while credits were still deducted". Times and counts marked (assumed) are illustrative.
Drill figures are measured.*

## Summary
Generation ran inside the web request. Credits were deducted before the generation finished. When the backend
became slow or failed, requests timed out, the deduction stayed, and users who retried were charged again.
There was no alert, so the problem was reported by users.

## Impact (assumed)
- Generation unavailable or unreliable for about 2 hours.
- Every failed or retried request during that window may have cost a credit.
- Support load and loss of user trust. No data exposure known.

## Root cause
Charging and doing the work were not one reliable state machine. A credit was taken up front with no
reservation, no refund path on failure and no idempotency key, so a timeout left money and result out of step.

Contributing factors: long work inside a synchronous request; no queue or retry limit; no job record to
reconcile against; monitoring watched only whether the site was up; no failure-path tests.

## Detection gap
Nothing measured job outcomes or compared credits with results. HTTP uptime can look normal while generation
fails. After the redesign, a failure drill raised GenerationFailures in 2 m 22 s and a killed worker raised
WorkerDown in 1 m 27 s.

## Timeline (assumed)
| Time | Event |
|---|---|
| 10:00 | Generation backend starts returning errors |
| 10:05 | Requests time out, users retry, further credits deducted |
| 10:40 | First user complaint |
| 11:05 | Engineer confirms from application logs |
| 11:30 | Generation disabled |
| 12:00 | Backend healthy, service restored |
| Next day | Affected users identified and credited |

## What went well / what was hard (assumed)
Well: disabling generation stopped further charges. Hard: without a job id, matching a deduction to a result
meant reading logs by hand.

## Finding affected users and refunding
1. Fix the window from the first backend error to recovery, with a 15 minute margin on each side.
2. For the old system: take all credit deductions in the window and left-join them to successfully delivered
   results. A deduction with no result is a candidate. Keep the query and its output as evidence.
3. For this system: run `scripts/reconcile_report.sql`. Query 1 lists failed jobs and any capture against them,
   query 2 unsettled reservations, query 3 balance against ledger.
4. Refund as new ledger entries (kind `grant`) with the incident id in the change record; never edit old rows.
   Apply in one transaction, make the script skip users already refunded, and have a second person review it.
5. Re-run query 3, then tell each affected user how many credits were returned.

## Corrective actions
| # | Action | Owner | Priority | Status |
|---|---|---|---|---|
| 1 | Asynchronous jobs with queue and bounded retries | Backend | P0 | Done |
| 2 | Reserve, capture on success, release on failure, unique ledger keys | Backend | P0 | Done |
| 3 | Reconciler for abandoned jobs | Backend | P0 | Done |
| 4 | Alerts on failures, backlog, worker health, ledger mismatch | SRE | P0 | Done |
| 5 | Tests for failure, duplicate delivery and concurrency in CI | Backend | P1 | Written, CI not yet run |
| 6 | Alert rule tests, so a broken alert fails the build | SRE | P1 | Written, CI not yet run |
| 7 | Release approval and documented rollback | DevOps | P1 | Partly done |
| 8 | Circuit breaker: reject new jobs while the backend is failing | Backend | P2 | Open |
| 9 | Admin refund tool with audit log | Backend | P2 | Open |
| 10 | Quarterly failure drill | SRE | P2 | Open |

## What would have prevented or shortened it
- **Prevented:** reservation instead of early deduction; idempotency keys; tests that inject backend failure.
- **Shortened:** GenerationFailures alert (minutes instead of waiting for complaints); job ids in logs;
  one-command rollback and a switch to stop new generation requests.
- **Deployment controls:** tests and scans as required checks, smoke test after deploy, manual approval.

## Lessons
An alert that has never fired in a test cannot be trusted: the first drill showed the main failure alert was
silently broken. Money paths need database constraints, not only careful application code.
