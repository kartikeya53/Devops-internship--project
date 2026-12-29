"""LOCAL TEST ONLY. Injects generation failure, auth failures and request volume, then stops the worker."""
import os
import signal
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path

import httpx

API = "http://127.0.0.1:8000"
FLAG = Path(os.environ["FAIL_FLAG_FILE"])


def say(msg):
    print(datetime.now().strftime("%H:%M:%S"), msg, flush=True)


c = httpx.Client(base_url=API, timeout=20)
FLAG.touch()
say("INJECT generation failure")
for n in (1, 2):
    tok = c.post("/api/login", json={"email": f"user{n}@example.test", "password": os.environ["SEED_PASSWORD"]}).json()
    for _ in range(5):
        c.post("/api/generate", json={"prompt": "drill"},
               headers={"authorization": f"Bearer {tok['token']}", "idempotency-key": uuid.uuid4().hex})
say("10 jobs submitted")
say("INJECT bad tokens + high request volume for 100 s")
end = time.time() + 100
i = 0
while time.time() < end:
    c.get("/healthz")
    if i % 25 == 0:
        c.get("/api/me", headers={"authorization": "Bearer invalid"})
    i += 1
    time.sleep(0.008)
say(f"volume stopped after {i} requests")
time.sleep(130)
FLAG.unlink()
pid = int((Path(os.environ.get("RUN_DIR", Path(tempfile.gettempdir()) / "genqueue")) / "worker.pid").read_text())
os.kill(pid, signal.SIGKILL)
say("INJECT worker killed (SIGKILL)")
time.sleep(110)
say("drill done")
