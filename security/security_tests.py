"""Black-box checks against YOUR OWN test stack. Usage: security_tests.py http://127.0.0.1:8080"""
import json
import os
import sys
import time
import uuid

import httpx

BASE = sys.argv[1]
if not BASE.startswith(("http://127.0.0.1", "http://localhost")):
    sys.exit("local test targets only")
PASSWORD = os.environ["SEED_PASSWORD"]
UA = {"user-agent": "Mozilla/5.0 (security-test)"}
client = httpx.Client(base_url=BASE, headers=UA, timeout=20)
results = {}


def pace():
    time.sleep(0.15)  # stay under the edge limit for functional checks


def login(n):
    res = client.post("/api/login", json={"email": f"user{n}@example.test", "password": PASSWORD})
    res.raise_for_status()
    return {"authorization": f"Bearer {res.json()['token']}"}


a, b = login(1), login(2)
job = client.post("/api/generate", json={"prompt": "PRIVATE prompt of user1"},
                  headers={**a, "idempotency-key": uuid.uuid4().hex}).json()["job_id"]
pace()
res = client.get(f"/api/jobs/{job}", headers=b)
results["T1 user2 reads user1 job (IDOR)"] = res.status_code
pace()
results["T2 user2 list contains user1 job"] = any(j["id"] == job for j in client.get("/api/jobs", headers=b).json())
pace()
results["T3 job read without token"] = client.get(f"/api/jobs/{job}").status_code
pace()
results["T4 forged token"] = client.get("/api/me", headers={"authorization": "Bearer eyJhbGciOiJub25lIn0.eyJzdWIiOiIxIn0."}).status_code
pace()
results["T5 normal user calls admin stats"] = client.get("/api/admin/stats", headers=a).status_code
pace()
results["T6 /metrics reachable"] = client.get("/metrics").status_code
pace()
results["T7 API docs reachable"] = client.get("/openapi.json").status_code
pace()


def burst(n, call):
    codes = {}
    start = time.time()
    for _ in range(n):
        code = call().status_code
        codes[str(code)] = codes.get(str(code), 0) + 1
    return {"sent": n, "codes": codes, "seconds": round(time.time() - start, 1)}


results["T8 scrape: 500 rapid list requests"] = burst(500, lambda: client.get("/api/jobs?size=50", headers=b))
results["T9 scrape with python UA"] = client.get("/", headers={"user-agent": "python-requests/2"}).status_code
results["T10 password guessing, 60 tries"] = burst(
    60, lambda: client.post("/api/login", json={"email": "user3@example.test", "password": "wrong"}))
print(json.dumps(results, indent=2))
