"""Build observability: durations, queue waits, pass rate, Prometheus export."""
from __future__ import annotations

import statistics


def _p95(values: list) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[int(0.95 * (len(ordered) - 1))]


class BuildMetrics:
    def __init__(self):
        self.durations: list = []
        self.queue_waits: list = []
        self.results: list = []

    def record(self, duration_s: float, queue_wait_s: float, passed: bool):
        self.durations.append(duration_s)
        self.queue_waits.append(queue_wait_s)
        self.results.append(passed)

    def summary(self) -> dict:
        n = len(self.results)
        return {
            "steps": n,
            "passed": sum(1 for r in self.results if r),
            "pass_rate": (sum(1 for r in self.results if r) / n) if n else 0.0,
            "mean_duration_s": statistics.mean(self.durations) if self.durations else 0.0,
            "p95_duration_s": _p95(self.durations),
            "mean_queue_wait_s": (
                statistics.mean(self.queue_waits) if self.queue_waits else 0.0
            ),
        }

    def prometheus(self) -> str:
        s = self.summary()
        lines = [
            "# HELP ci_step_duration_seconds step duration in seconds",
            "# TYPE ci_step_duration_seconds summary",
            f"ci_steps_total {s['steps']}",
            f"ci_steps_passed {s['passed']}",
            f"ci_pass_rate {s['pass_rate']:.4f}",
            f"ci_step_duration_mean_seconds {s['mean_duration_s']:.2f}",
            f"ci_step_duration_p95_seconds {s['p95_duration_s']:.2f}",
            f"ci_queue_wait_mean_seconds {s['mean_queue_wait_s']:.2f}",
        ]
        return "\n".join(lines) + "\n"
