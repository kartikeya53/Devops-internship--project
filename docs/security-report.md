# Application security report

## Scope and method
Only my own local stack. `security/security_tests.py` was run twice:
- **Baseline:** the same code with hardening switched off on purpose: API connected as the database owner (so RLS did not
  apply), rate limits off, no edge proxy.
- **Hardened:** API as `app_api` with RLS, rate limits on, nginx in front.

![results](evidence/security-before-after.png)

Raw output: `evidence/security-baseline.json`, `evidence/security-hardened.json`, `evidence/edge-429-sample.log`.

## Attack surface
| Area | Items |
|---|---|
| Public routes | /, /app.js, /api/login, /api/generate, /api/jobs, /api/jobs/{id}, /api/me, /api/admin/stats, /healthz |
| Private | /metrics (API), :9101 (ops), Prometheus, Grafana, Postgres, Redis |
| Roles | anonymous, user, admin; DB roles app_api, app_worker, owner |
| Data stores | Postgres (accounts, prompts, results, credits), Redis (job ids, counters) |
| File storage / third parties | none. Supabase is not used, so RLS is native Postgres |

Frontend review: `app.js` contains no secrets, internal endpoints, prompts or business rules. It only calls the
public routes above (`evidence/frontend-review.txt`). The token is kept in memory, not localStorage.

## Findings register
Owner is me for all items in this assignment; the role in brackets is who would own it in a team.

| ID | Severity | Asset | Finding and evidence | Impact | Fix | Retest |
|---|---|---|---|---|---|---|
| F-01 | High | prompts, results | Another user's job readable and listed (T1, T2) | data leak | RLS + non-owner DB role (backend) | Fixed: 404, not listed |
| F-02 | Medium | API, data | 500/500 rapid list requests served (T8) | bulk extraction | edge + per-user limits (platform) | Fixed: 23 served, 477 got 429 |
| F-03 | High | accounts | 60/60 password guesses processed (T10) | account takeover | login limit at edge and app (backend) | Fixed: 4 processed, 56 got 429 |
| F-04 | Low | pages | Scripted user agent accepted (T9) | easy scraping | UA block at edge (platform) | Fixed: 403, but spoofable |
| F-05 | Medium | internal metrics | /metrics public (T6) | recon | deny at edge (platform) | Fixed: 404 at edge |
| F-06 | Medium | alerting | Failure alert could never fire (drill 1) | incident missed | fix PromQL + rule test (SRE) | Fixed: fired in 2 m 22 s |
| F-07 | Medium | queue | Redis has no password | fake jobs if network is breached | Redis ACL (platform) | **Open** |
| F-08 | Low | sessions | Tokens cannot be revoked before 1 h expiry | stolen token stays valid | deny-list (backend) | **Open** |
| F-09 | Medium | database | `ops` uses the owner role | large blast radius | dedicated role (backend) | **Open** |
| F-10 | Low | alerting | Requests rejected at the edge do not reach Prometheus | blocked floods are invisible | export edge logs (SRE) | **Open** |
| F-11 | Low | CI | Actions pinned by tag, not commit SHA | supply chain | pin SHAs (DevOps) | **Open** |
| F-12 | Medium | transport | Local/compose edge is plain HTTP | sniffing | TLS at Cloudflare or nginx (platform) | **Open** |

## Edge controls: what they can and cannot stop
Can: single-source floods, fast password guessing, lazy scripts, direct access to /metrics.
Cannot: a botnet using many IPs, a browser-like scraper that stays under the limit, a real user copying their
own data, or any authorization bug. Authorization is enforced in the database for that reason.
The Cloudflare rules in `infra/terraform` are written but **not applied or tested**, so bot challenges are
not demonstrated.

## CI gates
| Check | Blocks release | Warns only |
|---|---|---|
| Tests, lint, alert rule test | any failure | |
| gitleaks | any secret | |
| pip-audit | any known vulnerability | |
| bandit | medium and high | low |
| Trivy image | CRITICAL with a fix | HIGH |

Run locally on 29 Dec 2026: pip-audit found no known vulnerabilities, bandit had no medium or high
findings (2 low). Trivy and the GitHub workflow itself have not been run.

Security alerts configured: AuthFailureSpike and AbnormalRequestVolume (both fired in the drill).
