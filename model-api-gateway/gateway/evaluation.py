"""Continuous evaluation pipeline for the model API gateway.

The gateway ships a new model version or prompt change only when the
numbers say it is safe. This module runs automated benchmarks against
a model backend, tracks accuracy over time, and raises the rollback
signal the canary controller listens for:

- Benchmark — run a set of eval cases through a scoring function and
  report accuracy (plain and weighted), per-category accuracy, and
  p50/p95 latency.
- EvalHistory — keep every run; the baseline is the rolling mean of
  earlier runs, so one noisy run cannot move the bar by itself.
- Rollback decision — accuracy dipping below baseline by more than
  `dip_threshold`, or the error rate spiking past `error_threshold`,
  produces a plain-word reason to roll back; otherwise None.

All cases and scorers here are synthetic; nothing in this module calls
a real model or describes real traffic.
"""

import statistics
import threading
import time


class EvalCase:
    """One benchmark case: a prompt, the expected answer, a weight."""

    def __init__(self, prompt, expected, weight=1.0, category="general"):
        self.prompt = prompt
        self.expected = expected
        self.weight = float(weight)
        self.category = category


class BenchmarkResult:
    """Outcome of one benchmark run."""

    def __init__(self, accuracy, weighted_accuracy, n, latency_p50_ms,
                 latency_p95_ms, error_rate, per_category):
        self.accuracy = accuracy
        self.weighted_accuracy = weighted_accuracy
        self.n = n
        self.latency_p50_ms = latency_p50_ms
        self.latency_p95_ms = latency_p95_ms
        self.error_rate = error_rate
        self.per_category = per_category

    def to_dict(self):
        return {
            "accuracy": round(self.accuracy, 4),
            "weighted_accuracy": round(self.weighted_accuracy, 4),
            "n": self.n,
            "latency_p50_ms": round(self.latency_p50_ms, 2),
            "latency_p95_ms": round(self.latency_p95_ms, 2),
            "error_rate": round(self.error_rate, 4),
            "per_category": {k: round(v, 4) for k, v in self.per_category.items()},
        }


def _percentile(values, pct):
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = (len(ordered) - 1) * (pct / 100.0)
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    frac = rank - low
    return ordered[low] * (1 - frac) + ordered[high] * frac


def run_benchmark(cases, scorer):
    """Run `cases` through `scorer` and score the run.

    `scorer(case)` returns `(answer, latency_ms)`; raising counts as an
    error for that case. An answer counts as correct when it equals the
    case's expected answer.
    """
    latencies = []
    correct = 0
    weighted_correct = 0.0
    total_weight = 0.0
    errors = 0
    per_category = {}
    for case in cases:
        total_weight += case.weight
        cat = per_category.setdefault(case.category, [0, 0.0])
        try:
            answer, latency_ms = scorer(case)
            latencies.append(float(latency_ms))
        except Exception:
            errors += 1
            continue
        if answer == case.expected:
            correct += 1
            weighted_correct += case.weight
            cat[0] += 1
        cat[1] += case.weight
    n = len(cases)
    per_category_accuracy = {
        k: (v[0] / v[1] if v[1] else 0.0) for k, v in per_category.items()
    }
    return BenchmarkResult(
        accuracy=(correct / n) if n else 0.0,
        weighted_accuracy=(weighted_correct / total_weight) if total_weight else 0.0,
        n=n,
        latency_p50_ms=_percentile(latencies, 50),
        latency_p95_ms=_percentile(latencies, 95),
        error_rate=(errors / n) if n else 0.0,
        per_category=per_category_accuracy,
    )


class EvalHistory:
    """Rolling record of benchmark runs and the rollback decision."""

    def __init__(self, dip_threshold=0.05, error_threshold=0.05,
                 baseline_window=5):
        self.dip_threshold = float(dip_threshold)
        self.error_threshold = float(error_threshold)
        self.baseline_window = int(baseline_window)
        self._lock = threading.Lock()
        self.runs = []  # list of (timestamp, BenchmarkResult)

    def record(self, result):
        with self._lock:
            self.runs.append((time.time(), result))
        return result

    def baseline_accuracy(self):
        """Rolling mean accuracy of earlier runs (excludes the latest)."""
        with self._lock:
            earlier = [r.accuracy for _, r in self.runs[:-1]]
        if not earlier:
            return None
        return statistics.fmean(earlier[-self.baseline_window:])

    def latest(self):
        with self._lock:
            return self.runs[-1][1] if self.runs else None

    def should_rollback(self):
        """Return a plain-word rollback reason, or None when safe."""
        latest = self.latest()
        if latest is None:
            return None
        if latest.error_rate > self.error_threshold:
            return (f"error rate {latest.error_rate:.1%} is above the "
                    f"{self.error_threshold:.1%} limit")
        baseline = self.baseline_accuracy()
        if baseline is not None:
            dip = baseline - latest.accuracy
            if dip > self.dip_threshold:
                return (f"accuracy {latest.accuracy:.1%} is "
                        f"{dip:.1%} below the {baseline:.1%} baseline")
        return None
