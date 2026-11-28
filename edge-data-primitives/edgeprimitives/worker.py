"""Batch task worker for the Queues-style primitive.

The JD's Data Primitives team runs asynchronous tasks (Queues) at global
scale: a worker leases a batch, runs a handler per message, acks successes,
nacks failures (which then back off exponentially before retry), and records
every attempt in Metrics so alert rules can fire on error rate, p95 latency,
or queue depth. One bad message never kills the batch: its exception is
caught, recorded, and the worker moves on to the next message.
"""

import time
from collections.abc import Callable

from .monitoring import AlertRule, Metrics, evaluate_alerts
from .queue import MessageQueue


class TaskWorker:
    """Lease-process-ack loop over a MessageQueue with metrics and alerts."""

    def __init__(self, queue: MessageQueue, metrics: Metrics | None = None,
                 alert_rules: list[AlertRule] | None = None):
        self.queue = queue
        self.metrics = metrics or Metrics()
        self.alert_rules = alert_rules or []
        self.processed = 0
        self.failed = 0
        self.dead_lettered = 0

    def run_once(self, handler: Callable[[dict], None], batch_size: int = 10,
                 operation: str = "process_task") -> dict:
        """Lease one batch, run the handler per message, return a summary."""
        leased = self.queue.lease(batch_size=batch_size)
        for message in leased:
            started = time.perf_counter()
            try:
                handler(message["body"])
            except Exception as exc:  # one bad message must not kill the batch
                latency_ms = (time.perf_counter() - started) * 1000
                self.metrics.record(operation, latency_ms, ok=False)
                self.failed += 1
                outcome = self.queue.nack(message["id"], f"{type(exc).__name__}: {exc}")
                if outcome == "dead-lettered":
                    self.dead_lettered += 1
            else:
                latency_ms = (time.perf_counter() - started) * 1000
                self.metrics.record(operation, latency_ms, ok=True)
                self.queue.ack(message["id"])
                self.processed += 1
        return self.summary()

    def run_until_empty(self, handler: Callable[[dict], None], batch_size: int = 10,
                        max_batches: int = 100, operation: str = "process_task") -> dict:
        """Keep running batches until the queue is empty or max_batches is hit.

        Stops early when a batch leases nothing (queue empty or every message
        still hidden behind a retry backoff), so a poison message cannot spin
        the worker forever.
        """
        for _ in range(max_batches):
            before = self.processed + self.failed
            self.run_once(handler, batch_size=batch_size, operation=operation)
            if self.processed + self.failed == before:
                break
        return self.summary()

    def alerts(self) -> list[str]:
        """Evaluate alert rules against live metrics plus current queue depth."""
        return evaluate_alerts(
            self.metrics, self.alert_rules,
            {"queue.depth": float(self.queue.depth())},
        )

    def summary(self) -> dict:
        return {
            "processed": self.processed,
            "failed": self.failed,
            "dead_lettered": self.dead_lettered,
            "queue_depth": self.queue.depth(),
            "dead_letters": self.queue.dead_letter_count(),
            "metrics": self.metrics.summary(),
        }
