# Load test report

## Environment
- One Linux VM: 2 vCPU (Intel Xeon 2.30 GHz), 7 GB RAM. Ubuntu 24.04, Python 3.13.
- PostgreSQL 16.16, Redis 7.0.15, one uvicorn process, one Celery worker (threads pool). Native processes,
  **not** Docker. Load generator on the same VM.
- Locust 2.48.0, 50 users, all started at once, 4 minutes each run. Locust hit the API directly (port 8000),
  not through nginx, because all users share one IP.
- Login limit raised to 500/min for the same reason. Other limits unchanged.
- Each user: log in, create a job, poll every 3 s until done, create the next.

Script: `loadtest/locustfile.py`, runner: `loadtest/run.sh <label> 4m`.

## Results
| Metric | Before (2 threads) | After (64 threads) |
|---|---|---|
| Jobs accepted | 57 | 217 |
| Jobs completed (seen by users) | 7 | 168 |
| Completed per minute | 1.75 | 42 |
| Median / p95 time to result | 130.8 s / 200.1 s | 63.1 s / 90.2 s |
| Max queue length | 48 | 0 |
| Max oldest queued age | 233 s | 0 s |
| HTTP requests / failures | 4007 / 0 | 4148 / 0 |
| POST /api/generate median / p95 | 260 / 1100 ms | 11 / 670 ms |
| GET /api/jobs/{id} median / p95 | 11 / 28 ms | 8 / 26 ms |

![before after](evidence/load-before-after.png)

"Before" times only cover the 7 jobs that finished, so they understate the real wait. Both runs end with jobs
still in progress.

## What broke first
Worker capacity. With 2 threads and about 60 s per job the system can finish about 2 jobs per minute, while
50 users want about 50. The API stayed healthy, so request metrics alone would not have shown the problem.
The QueueBacklog alert did (`evidence/dashboard-before-backlog.png`).

## What I changed
`WORKER_CONCURRENCY` from 2 to 64. The simulated job only sleeps, so threads are cheap. **A real CPU or GPU
model would not scale like this**; capacity would then come from more worker replicas and provider limits.

## Second observation (not changed)
Login is slow when 50 users arrive together (median about 2.0 s and 1.2 s in the two runs). The likely cause is
scrypt hashing on 2 vCPUs; I did not profile it. The difference between the runs is not from my change.
