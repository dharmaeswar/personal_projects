"""Priority scheduling of build steps across a fixed worker pool.

Simulated clock: no real sleeping. A ready step is one whose
dependencies have finished; ready steps are picked by highest
priority, then longest duration, then name, so long builds start
early and the queue drains instead of stalling at the end.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ScheduledJob:
    step: str
    worker: int
    start_s: float
    end_s: float


def schedule(graph, workers: int):
    if workers < 1:
        raise ValueError("workers must be at least 1")
    graph.order()  # raises on a cycle or an unknown dependency
    done: set = set()
    pending: set = set(graph.steps)
    running: list = []  # (end_s, worker, step)
    free = list(range(workers))
    jobs: list = []
    t = 0.0
    while pending or running:
        while free and pending:
            ready = [n for n in graph.ready(done) if n in pending]
            if not ready:
                break
            ready.sort(
                key=lambda n: (
                    -graph.steps[n].priority,
                    -graph.steps[n].duration_s,
                    n,
                )
            )
            n = ready[0]
            w = free.pop(0)
            s = graph.steps[n]
            jobs.append(ScheduledJob(n, w, t, t + s.duration_s))
            running.append((t + s.duration_s, w, n))
            pending.discard(n)
        if not running:
            raise ValueError("deadlock: no runnable step")
        running.sort()
        t, w, n = running.pop(0)
        free.append(w)
        free.sort()
        done.add(n)
    return jobs


def makespan(jobs):
    return max((j.end_s for j in jobs), default=0.0)
