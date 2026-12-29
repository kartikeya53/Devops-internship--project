# Monitoring

Metrics come from the API (`/metrics`: rate, status codes, latency, auth failures, throttles) and from `ops`
(queue length, job states, oldest queued age, retries, failures, worker heartbeat, credit mismatch).
All services log one JSON object per line with `request_id` and/or `job_id`.

| Alert | Condition | Type |
|---|---|---|
| WorkerDown | no heartbeat 1 m | availability |
| GenerationFailures | retrying + failed(5 m) >= 5 for 1 m | incident detector |
| QueueBacklog | oldest job > 120 s for 1 m | capacity |
| CreditLedgerMismatch | reserved != open jobs for 1 m | money safety (not triggered in testing) |
| ApiDown / ApiErrorRate | scrape fails / 5xx > 5% | availability (not triggered in testing) |
| AuthFailureSpike | > 20 failures per minute | security |
| AbnormalRequestVolume | > 50 req/s for 30 s | security |

## Measured in the drill (scripts/incident_drill.py, times IST)
| Injected | Alert | Delay |
|---|---|---|
| 15:10:57 generation failure, 10 jobs | GenerationFailures at 15:13:19 | 2 m 22 s |
| 15:14:47 worker SIGKILL | WorkerDown at 15:16:14 | 1 m 27 s |

Evidence: `evidence/alerts-firing-drill.png`, `evidence/alerts-received.jsonl`, `evidence/drill-timeline.log`,
`evidence/trace-one-failed-job.jsonl` (one job followed from API request to credit release).

**Bug found by the first drill:** GenerationFailures never fired because the two metrics in the expression had
different labels, so PromQL returned nothing. Fixed with `ignoring(status)` and covered by
`monitoring/alerts.test.yml`. Evidence: `evidence/drill1-alerts.jsonl`.

The dashboard screenshots show the small dashboard in `monitoring/dashboard/`. The Grafana dashboard in
`monitoring/grafana/` is provided for compose and has not been run.

In the drill, the bad tokens and the request burst were sent straight to the API, not through nginx.

## Worker crash recovery (scripts/recovery_test.sh)
The worker was killed with SIGKILL during a job and restarted. The reconciler requeued the job, it succeeded on
attempt 2 and the ledger shows one reserve and one capture. Evidence: `evidence/recovery-test.txt`.
