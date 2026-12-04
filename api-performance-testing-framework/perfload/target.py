"""Local target server used by the demo and the test suite.

A tiny stdlib HTTP server with three endpoints so the framework can be
exercised without any external service:

- ``/fast`` — replies immediately with 200.
- ``/slow?delay=<seconds>`` — sleeps, then replies 200 (default delay 0.2s).
- ``/flaky`` — replies 500 on every third request, 200 otherwise.

Nothing here is a real service; the server exists only so load tests have a
deterministic target to measure.
"""

import itertools
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


class _Handler(BaseHTTPRequestHandler):
    counter = itertools.count(1)

    def log_message(self, *args):  # keep test/demo output clean
        pass

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/fast":
            self._send(200, b"ok")
        elif parsed.path == "/slow":
            delay = float(parse_qs(parsed.query).get("delay", ["0.2"])[0])
            import time
            time.sleep(delay)
            self._send(200, b"ok")
        elif parsed.path == "/flaky":
            n = next(self.counter)
            self._send(500 if n % 3 == 0 else 200, b"ok")
        else:
            self._send(404, b"not found")

    def _send(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def start(port=0):
    """Start the server on a free port; returns (server, base_url)."""
    server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"
