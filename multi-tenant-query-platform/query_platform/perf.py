"""P50/P95 latency measurement and a concurrent load harness.

Collections Infra work is judged in percentiles, not averages: a query
that is fast on average but slow at P95 still breaks the experience for
the largest workspaces. This module measures that honestly on the local
model:

- LatencyRecorder keeps every sample per operation and reports count,
  P50, P95, and max with nearest-rank percentiles. No sampling, no
  averaging away the tail.
- LoadHarness drives mixed read/write load with a thread pool: each
  worker issues queries and batched writes against the shared service
  and records its own latency. A single lock serialises service calls
  inside the harness — the in-memory store is not built for true
  parallel mutation, and the numbers are reported as local-model
  numbers, not production benchmarks. The harness measures the shape
  of the load (tail latency, throughput, conflict rate), not a real
  deployment.
"""

from __future__ import annotations

import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .writes import WritePath


def percentile(samples: list[float], p: float) -> float | None:
    """Nearest-rank percentile. Returns None for an empty sample list."""
    if not samples:
        return None
    ordered = sorted(samples)
    rank = math.ceil(p / 100 * len(ordered))
    return ordered[max(rank - 1, 0)]


class LatencyRecorder:
    def __init__(self):
        self._samples: dict[str, list[float]] = {}

    def record(self, op: str, latency_ms: float) -> None:
        self._samples.setdefault(op, []).append(latency_ms)

    def summary(self) -> dict:
        out = {}
        for op, samples in self._samples.items():
            out[op] = {
                "count": len(samples),
                "p50_ms": percentile(samples, 50),
                "p95_ms": percentile(samples, 95),
                "max_ms": max(samples) if samples else None,
            }
        return out

    def counts(self) -> dict[str, int]:
        return {op: len(v) for op, v in self._samples.items()}


class LoadHarness:
    """Mixed read/write load against one platform service.

    Workers alternate between querying a collection and writing a new
    row through the batched write path, flushing each batch. Every
    operation is timed and recorded; write conflicts are counted.
    """

    def __init__(self, service, recorder: LatencyRecorder | None = None):
        self.service = service
        self.recorder = recorder or LatencyRecorder()
        self._lock = threading.Lock()
        self._errors = 0

    def run(self, tenant: str, collection: str, workers: int = 4,
            ops_per_worker: int = 50) -> dict:
        def worker(worker_id: int):
            path = WritePath(self.service, max_pending=1000)
            for i in range(ops_per_worker):
                doc_id = f"load-{worker_id}-{i}"
                if i % 3 == 0:
                    start = time.perf_counter()
                    try:
                        with self._lock:
                            self.service.query(tenant, collection,
                                               {"filter": {"status": "open"}})
                    except Exception:
                        self._errors += 1
                    finally:
                        self.recorder.record(
                            "query", (time.perf_counter() - start) * 1000)
                else:
                    start = time.perf_counter()
                    try:
                        with self._lock:
                            path.submit(tenant, collection, doc_id,
                                        {"title": f"load row {doc_id}",
                                         "status": "open", "amount": i})
                            path.flush()
                    except Exception:
                        self._errors += 1
                    finally:
                        self.recorder.record(
                            "write", (time.perf_counter() - start) * 1000)

        start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(worker, w) for w in range(workers)]
            for f in futures:
                f.result()
        elapsed_s = time.perf_counter() - start
        total_ops = workers * ops_per_worker
        return {
            "workers": workers,
            "operations": total_ops,
            "elapsed_s": round(elapsed_s, 3),
            "throughput_ops_per_s": round(total_ops / elapsed_s, 1) if elapsed_s else None,
            "errors": self._errors,
            "latency": self.recorder.summary(),
        }
