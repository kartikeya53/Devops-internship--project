"""Demo receiver: prints each alert as a JSON line. Swap for Slack/email in real use."""
import json
import os
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        for a in body.get("alerts", []):
            print(json.dumps({"received": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                              "status": a["status"], "alert": a["labels"]["alertname"],
                              "severity": a["labels"].get("severity"),
                              "summary": a["annotations"].get("summary")}), flush=True)
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


ThreadingHTTPServer((os.environ.get("BIND", "127.0.0.1"), 9095), Handler).serve_forever()
