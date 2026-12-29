# Known limitations
**Not run or verified**
- `docker compose` stack (only `docker compose config` passed; the test VM could not pull images).
- GitHub Actions workflow, image build, Trivy scan.
- Terraform for Cloudflare (not validated or applied).
- Grafana dashboard (screenshots are from the small dashboard in `monitoring/dashboard`).
- ApiDown, ApiErrorRate and CreditLedgerMismatch alerts were never triggered.

**Design gaps**
- Single instance of API, Redis, Postgres. No backups or high availability.
- No signup, password reset or token revocation. No admin refund endpoint.
- The frontend is deliberately minimal.
- Load test ran on one 2 vCPU machine with the load generator on it, for 4 minutes per run.
- Generation is simulated; real model latency, cost and provider errors will differ.
- Open security findings F-07 to F-12 in the security report.
