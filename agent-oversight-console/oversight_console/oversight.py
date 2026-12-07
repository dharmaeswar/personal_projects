"""Sampled human oversight for long-running agent work.

A person cannot review every step of a long task, so the console reviews a
sample (default 20%) and estimates the true step error rate from it with a
Wilson score interval.  The report states the review work saved.
"""

from __future__ import annotations

import math
import random

DEFAULT_SAMPLE_RATE = 0.20


def sample_steps(steps: list, rate: float = DEFAULT_SAMPLE_RATE,
                 seed: int = 0) -> list:
    """Return the indices of the steps selected for human review."""
    if not 0 < rate <= 1:
        raise ValueError("sample rate must be in (0, 1]")
    rng = random.Random(seed)
    return [i for i in range(len(steps)) if rng.random() < rate]


def wilson_interval(errors: int, n: int, z: float = 1.96) -> tuple:
    """Wilson score interval for a proportion. Returns (low, high)."""
    if n == 0:
        return (0.0, 0.0)
    p = errors / n
    denom = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    low = max(0.0, (centre - margin) / denom)
    high = min(1.0, (centre + margin) / denom)
    return (round(low, 3), round(high, 3))


def review_summary(task: dict, rate: float = DEFAULT_SAMPLE_RATE,
                   seed: int = 0) -> dict:
    """Review a sample of a task's steps and estimate its error rate.

    A step counts as an error if it stalled (the agent could not finish it
    without help).  The estimate comes only from the reviewed sample.
    """
    steps = task["steps"]
    sampled = sample_steps(steps, rate, seed)
    errors = sum(1 for i in sampled if steps[i]["status"] == "stalled")
    true_errors = sum(1 for s in steps if s["status"] == "stalled")
    low, high = wilson_interval(errors, len(sampled))
    reviewed = len(sampled)
    return {
        "task_id": task["task_id"],
        "steps_total": len(steps),
        "steps_reviewed": reviewed,
        "errors_found": errors,
        "sampled_error_rate": round(errors / reviewed, 3) if reviewed else 0.0,
        "estimated_error_rate_ci": [low, high],
        "true_error_rate": round(true_errors / len(steps), 3) if steps else 0.0,
        "review_burden_saved_pct": round(100 * (1 - reviewed / len(steps)), 1)
        if steps else 0.0,
    }
