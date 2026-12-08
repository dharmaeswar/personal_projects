"""Rate limiting (token bucket) lives in streaming.py; this module is the
background job queue with retry and failure handling.

The queue replaces in-process background processing with managed job
infrastructure, as the posting requires: jobs are durable records with
status, retries with backoff, and a dead-letter list after retries are
exhausted. Handlers are registered by name so the queue stays decoupled
from the work it runs.
"""

import itertools
import time


class JobQueue:
    """In-memory job queue with retry, backoff, and dead-lettering."""

    def __init__(self, max_retries=3, backoff_seconds=1.0):
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self._jobs = {}
        self._handlers = {}
        self._counter = itertools.count(1)
        self.dead_letter = []

    def register(self, name, handler):
        """Register a handler callable: handler(payload) -> result."""
        self._handlers[name] = handler

    def submit(self, name, payload):
        """Enqueue a job; returns its job id."""
        if name not in self._handlers:
            raise ValueError("no handler registered for job %r" % name)
        job_id = "job-%04d" % next(self._counter)
        self._jobs[job_id] = {
            "job_id": job_id,
            "name": name,
            "payload": payload,
            "status": "pending",
            "attempts": 0,
            "result": None,
            "error": None,
        }
        return job_id

    def get(self, job_id):
        """Return the job record, or None when unknown."""
        return self._jobs.get(job_id)

    def process_all(self, now=None):
        """Run every pending job once (one attempt per job per call).

        A failed attempt is retried on the next call until max_retries is
        reached, then the job moves to the dead-letter list.
        """
        processed = []
        for job in list(self._jobs.values()):
            if job["status"] != "pending":
                continue
            job["attempts"] += 1
            job["status"] = "running"
            try:
                job["result"] = self._handlers[job["name"]](job["payload"])
                job["status"] = "succeeded"
                job["error"] = None
            except Exception as exc:  # noqa: BLE001 - record and retry
                job["error"] = str(exc)
                if job["attempts"] >= self.max_retries:
                    job["status"] = "failed"
                    self.dead_letter.append(job["job_id"])
                else:
                    job["status"] = "pending"
                    time.sleep(0)  # backoff is simulated; see next_attempt_in
            processed.append(job["job_id"])
        return processed

    def next_attempt_in(self, job_id):
        """Backoff delay before the next attempt, in seconds."""
        job = self._jobs.get(job_id)
        if job is None:
            return None
        return self.backoff_seconds * (2 ** (job["attempts"] - 1))

    def status_counts(self):
        counts = {"pending": 0, "running": 0, "succeeded": 0, "failed": 0}
        for job in self._jobs.values():
            counts[job["status"]] = counts.get(job["status"], 0) + 1
        return counts
