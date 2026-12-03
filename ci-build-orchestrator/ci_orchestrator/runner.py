"""Run a whole CI build: schedule steps, use the cache, retry failures once.

Outcomes are supplied by the caller as {step: [pass/fail per attempt]},
so a run is fully deterministic and testable. A step that fails its
first attempt and passes on retry is reported as flaky-passed. A step
whose inputs hash to a cached entry is skipped (duration 0) and
reported as cached. Failures are triaged from the supplied logs.
"""
from __future__ import annotations

from .cache import BuildCache, content_hash
from .flaky import classify
from .metrics import BuildMetrics
from .scheduler import makespan, schedule
from .triage import triage


def run_build(graph, outcomes=None, failure_logs=None, files=None,
              cache=None, workers=3, max_retries=1):
    outcomes = outcomes or {}
    failure_logs = failure_logs or {}
    files = files or {}
    jobs = schedule(graph, workers)
    metrics = BuildMetrics()
    steps = []
    for job in sorted(jobs, key=lambda j: (j.start_s, j.step)):
        step = graph.steps[job.step]
        cached = False
        key = None
        if cache is not None and step.cacheable:
            key = content_hash({job.step: files.get(job.step, "")})
            if cache.lookup(key) is not None:
                cached = True
        attempts = outcomes.get(job.step, [True])
        retries = 0
        passed = False
        if cached:
            passed = True
            duration = 0.0
        else:
            for i in range(max_retries + 1):
                retries = i
                ok = attempts[i] if i < len(attempts) else False
                if ok:
                    passed = True
                    break
            duration = step.duration_s * (retries + 1)
            if passed and key is not None:
                cache.put(key, {"step": job.step, "status": "ok"})
        history = attempts[: retries + 1] if not cached else [True]
        metrics.record(duration, job.start_s, passed)
        entry = {
            "step": job.step,
            "kind": step.kind,
            "worker": job.worker,
            "start_s": job.start_s,
            "scheduled_end_s": job.end_s,
            "duration_s": duration,
            "cached": cached,
            "retries": retries,
            "status": "passed" if passed else "failed",
            "flaky": classify(history) == "flaky",
        }
        if not passed:
            entry["triage"] = triage(failure_logs.get(job.step, ""))
        steps.append(entry)
    return {
        "steps": steps,
        "scheduled_makespan_s": makespan(jobs),
        "total_step_time_s": sum(s["duration_s"] for s in steps),
        "passed": sum(1 for s in steps if s["status"] == "passed"),
        "failed": [s["step"] for s in steps if s["status"] == "failed"],
        "cached_steps": [s["step"] for s in steps if s["cached"]],
        "flaky_steps": [s["step"] for s in steps if s["flaky"]],
        "cache_hits": cache.hits if cache is not None else 0,
        "cache_misses": cache.misses if cache is not None else 0,
        "metrics": metrics.summary(),
        "prometheus": metrics.prometheus(),
    }
