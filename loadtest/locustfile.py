"""Each user logs in, creates a job, polls until it finishes, then creates the next one."""
import itertools
import os
import uuid

import gevent
from locust import HttpUser, constant, events, task

ids = itertools.count(1)
done_times = []


class Creator(HttpUser):
    wait_time = constant(1)

    def on_start(self):
        email = f"user{next(ids)}@example.test"
        res = self.client.post("/api/login", json={"email": email, "password": os.environ["SEED_PASSWORD"]})
        self.client.headers["authorization"] = f"Bearer {res.json()['token']}"

    @task
    def create_and_wait(self):
        start = gevent.get_hub().loop.now()
        res = self.client.post("/api/generate", json={"prompt": "load test"},
                               headers={"idempotency-key": uuid.uuid4().hex})
        if res.status_code != 202:
            return
        job_id = res.json()["job_id"]
        while True:
            gevent.sleep(3)
            job = self.client.get(f"/api/jobs/{job_id}", name="/api/jobs/[id]").json()
            if job.get("status") in ("succeeded", "failed"):
                done_times.append(gevent.get_hub().loop.now() - start)
                return


@events.quitting.add_listener
def report(**_):
    done_times.sort()
    if done_times:
        n = len(done_times)
        print(f"JOBS completed={n} median_s={done_times[n // 2]:.1f} p95_s={done_times[int(n * .95) - 1]:.1f}")
    else:
        print("JOBS completed=0")
