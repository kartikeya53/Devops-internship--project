"""Serve the dashboard and proxy Prometheus API requests on one origin."""
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

PROMETHEUS_URL = "http://prometheus:9090"


class DashboardHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if not self.path.startswith("/api/"):
            return super().do_GET()

        try:
            with urlopen(PROMETHEUS_URL + self.path, timeout=10) as response:
                body = response.read()
                status = response.status
                content_type = response.headers.get("Content-Type", "application/json")
        except HTTPError as exc:
            body = exc.read()
            status = exc.code
            content_type = exc.headers.get("Content-Type", "application/json")
        except (URLError, TimeoutError) as exc:
            body = json.dumps({"status": "error", "error": "Prometheus unavailable",
                               "detail": str(exc)}).encode()
            status = 502
            content_type = "application/json"

        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 3000), DashboardHandler).serve_forever()
