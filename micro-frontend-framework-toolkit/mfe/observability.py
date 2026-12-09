"""Frontend observability: web-vitals budgets and error tracking.

The framework gives every tenant the same telemetry: Core Web Vitals
style metrics (LCP, INP, CLS) recorded per route, checked against the
budgets the framework publishes, plus a counted error log. Reports give
p50/p95 per route and metric so developers can see exactly which route
broke its budget.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Framework-published budgets (Core Web Vitals "good" thresholds).
BUDGETS_MS = {"LCP": 2500, "INP": 200}
BUDGETS_UNIT = {"CLS": 0.10}


@dataclass
class MetricSample:
    route: str
    metric: str  # "LCP", "INP", or "CLS"
    value: float


@dataclass
class ErrorEvent:
    route: str
    message: str
    count: int = 1


class FrontendObservability:
    """Record vitals samples and errors; report against budgets."""

    def __init__(self) -> None:
        self._samples: list[MetricSample] = []
        self._errors: list[ErrorEvent] = []

    def record(self, route: str, metric: str, value: float) -> None:
        if metric not in BUDGETS_MS and metric not in BUDGETS_UNIT:
            raise ValueError(f"unknown metric {metric!r}")
        self._samples.append(MetricSample(route, metric, value))

    def record_error(self, route: str, message: str) -> None:
        for event in self._errors:
            if event.route == route and event.message == message:
                event.count += 1
                return
        self._errors.append(ErrorEvent(route, message))

    def _budget_for(self, metric: str) -> float:
        if metric in BUDGETS_MS:
            return BUDGETS_MS[metric]
        return BUDGETS_UNIT[metric]

    def _percentile(self, values: list[float], pct: float) -> float:
        if not values:
            return 0.0
        ordered = sorted(values)
        index = min(len(ordered) - 1, int(pct / 100 * len(ordered)))
        return ordered[index]

    def route_report(self, route: str) -> dict:
        """p50/p95 per metric for one route, with budget violations."""
        report: dict[str, dict] = {}
        for metric in ("LCP", "INP", "CLS"):
            values = [
                s.value
                for s in self._samples
                if s.route == route and s.metric == metric
            ]
            if not values:
                continue
            budget = self._budget_for(metric)
            report[metric] = {
                "samples": len(values),
                "p50": self._percentile(values, 50),
                "p95": self._percentile(values, 95),
                "max": max(values),
                "budget": budget,
                "over_budget": sum(1 for v in values if v > budget),
            }
        return report

    def violations(self) -> list[str]:
        """Every recorded sample over its budget, as plain text."""
        found: list[str] = []
        for sample in self._samples:
            budget = self._budget_for(sample.metric)
            if sample.value > budget:
                found.append(
                    f"{sample.route} {sample.metric} {sample.value} "
                    f"exceeds budget {budget}"
                )
        return found

    def error_summary(self) -> list[dict]:
        return [
            {"route": e.route, "message": e.message, "count": e.count}
            for e in sorted(self._errors, key=lambda e: (-e.count, e.route))
        ]
