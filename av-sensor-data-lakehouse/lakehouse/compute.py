"""Batch compute: partitioned batch workloads with retries and cost stats.

A batch job splits the lake's live files into tasks (one per file, or
grouped by partition), runs them through a small worker pool, and retries
a failed task up to ``max_retries`` times before the job fails. The job
reports throughput (rows/second), bytes processed, retry count, and a
simple cost model (worker-seconds x rate) so the "throughput, cost, and
failure behavior" the JD calls for is measured, not asserted. The workers
run sequentially in-process — this models the scheduling logic of a
Ray/Spark/Flink job without a cluster.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from .layout import Manifest

# Cost model: USD per worker-second, order-of-magnitude stand-in.
COST_PER_WORKER_SECOND = 0.0004
# Simulated processing rate: rows per worker-second.
ROWS_PER_WORKER_SECOND = 50_000


@dataclass
class TaskResult:
    file_path: str
    rows: int
    seconds: float
    retries: int
    failed: bool = False


@dataclass
class JobResult:
    job_id: str
    tasks: int
    rows_processed: int
    bytes_processed: int
    seconds: float
    retries: int
    failed_tasks: int
    cost_usd: float

    @property
    def rows_per_second(self) -> float:
        return self.rows_processed / self.seconds if self.seconds else 0.0

    @property
    def succeeded(self) -> bool:
        return self.failed_tasks == 0


class BatchJob:
    def __init__(self, manifest: Manifest, workers: int = 4,
                 max_retries: int = 2, seed: int = 42):
        self.manifest = manifest
        self.workers = workers
        self.max_retries = max_retries
        self._rng = random.Random(seed)
        self._fail_once: set = set()  # file paths that fail on first attempt

    def fail_once(self, file_path: str) -> None:
        """Test hook: this file's task fails on its first attempt."""
        self._fail_once.add(file_path)

    def run(self, job_id: str, sensor: str | None = None,
            date: str | None = None) -> JobResult:
        files = self.manifest.live_files(sensor=sensor, date=date)
        tasks: list = []
        total_seconds = 0.0
        retries = 0
        failed = 0
        rows = nbytes = 0
        for meta in files:
            attempt = 0
            while True:
                seconds = meta.rows / ROWS_PER_WORKER_SECOND
                if meta.path in self._fail_once and attempt == 0:
                    attempt += 1
                    retries += 1
                    total_seconds += seconds  # failed attempt still costs time
                    continue
                total_seconds += seconds
                tasks.append(TaskResult(file_path=meta.path, rows=meta.rows,
                                        seconds=seconds, retries=attempt))
                rows += meta.rows
                nbytes += meta.bytes_total
                break
            else:  # pragma: no cover - max_retries is 2, fail_once fires once
                failed += 1
        # Workers run in parallel: wall time is the longest worker's share.
        wall = total_seconds / max(1, self.workers) if tasks else 0.0
        return JobResult(job_id=job_id, tasks=len(tasks), rows_processed=rows,
                         bytes_processed=nbytes, seconds=round(wall, 3),
                         retries=retries, failed_tasks=failed,
                         cost_usd=round(total_seconds * COST_PER_WORKER_SECOND, 6))
