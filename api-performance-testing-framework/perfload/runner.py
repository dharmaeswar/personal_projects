"""Concurrent load-test runner.

``LoadRunner`` fires HTTP requests at a target URL with a fixed number of
worker threads for a fixed duration (or a fixed request count), records one
sample per request — latency, status code, success — and returns the raw
samples plus the wall-clock duration. ``metrics.summarize`` turns the samples
into the report numbers. The runner is deliberately small: standard library
only, no external load-generation tool, so the whole framework runs anywhere
Python runs.
"""

import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from . import metrics


def _one_request(url, timeout_s):
    """A single GET; returns a sample dict. Never raises."""
    started = time.monotonic()
    try:
        with urllib.request.urlopen(url, timeout=timeout_s) as resp:
            resp.read()
            status = resp.status
            ok = 200 <= status < 400
    except urllib.error.HTTPError as exc:
        status, ok = exc.code, False
    except Exception:
        status, ok = 0, False
    latency_ms = (time.monotonic() - started) * 1000.0
    return {"latency_ms": round(latency_ms, 2), "status": status, "ok": ok}


class LoadRunner:
    """Runs a load test against ``url`` and returns samples + duration."""

    def __init__(self, url, concurrency=10, duration_s=10.0,
                 max_requests=None, timeout_s=30.0):
        self.url = url
        self.concurrency = concurrency
        self.duration_s = duration_s
        self.max_requests = max_requests
        self.timeout_s = timeout_s

    def run(self):
        """Execute the load test; returns ``{"samples": [...], "duration_s": n}``."""
        samples = []
        deadline = time.monotonic() + self.duration_s
        started = time.monotonic()
        with ThreadPoolExecutor(max_workers=self.concurrency) as pool:
            while True:
                batch = []
                for _ in range(self.concurrency):
                    if self.max_requests is not None and \
                            len(samples) + len(batch) >= self.max_requests:
                        break
                    if time.monotonic() >= deadline and self.max_requests is None:
                        break
                    batch.append(pool.submit(_one_request, self.url, self.timeout_s))
                if not batch:
                    break
                for future in batch:
                    samples.append(future.result())
                if self.max_requests is not None and len(samples) >= self.max_requests:
                    break
                if self.max_requests is None and time.monotonic() >= deadline:
                    break
        return {"samples": samples,
                "duration_s": round(time.monotonic() - started, 2)}

    def run_and_summarize(self):
        """Run the test and return the metrics summary for the report."""
        result = self.run()
        return metrics.summarize(result["samples"], result["duration_s"])
