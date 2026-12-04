"""Service-level objectives: benchmarks, KPIs and SLAs for a load-test run.

An SLA is a small set of thresholds a run must meet: a p95 latency ceiling,
a maximum error rate and a minimum throughput. ``evaluate`` checks a metrics
summary (the dict ``metrics.summarize`` returns) against the SLA and reports
each check separately, so a failing run says exactly which objective broke.
"""

from dataclasses import dataclass, field


@dataclass
class SLA:
    """One service-level objective for a load-test run."""

    name: str
    p95_ms: float | None = None
    max_error_rate_pct: float | None = None
    min_throughput_rps: float | None = None
    max_mean_latency_ms: float | None = None

    def evaluate(self, summary):
        """Check ``summary`` against every set threshold.

        Returns ``{"sla": name, "passed": bool, "checks": [...]}`` where each
        check names the objective, its threshold, the observed value and
        whether it passed. A threshold of None means "not part of this SLA".
        """
        checks = []

        def _check(label, observed, threshold, better):
            if threshold is None or observed is None:
                return
            passed = better(observed, threshold)
            checks.append({
                "check": label,
                "threshold": threshold,
                "observed": observed,
                "passed": passed,
            })

        _check("p95_ms", summary.get("p95_ms"), self.p95_ms,
               lambda obs, thr: obs <= thr)
        _check("error_rate_pct", summary.get("error_rate_pct"),
               self.max_error_rate_pct, lambda obs, thr: obs <= thr)
        _check("throughput_rps", summary.get("throughput_rps"),
               self.min_throughput_rps, lambda obs, thr: obs >= thr)
        _check("mean_latency_ms", summary.get("mean_latency_ms"),
               self.max_mean_latency_ms, lambda obs, thr: obs <= thr)
        return {
            "sla": self.name,
            "passed": all(c["passed"] for c in checks),
            "checks": checks,
        }


@dataclass
class Benchmark:
    """A named baseline a run is compared against.

    ``baseline`` is a metrics summary from an earlier run. ``tolerances`` maps
    a metric name to the worst acceptable relative change (e.g. 0.10 means the
    new p95 may be at most 10% worse than baseline). A metric that improved
    never counts as a regression.
    """

    name: str
    baseline: dict
    tolerances: dict = field(default_factory=lambda: {
        "p95_ms": 0.10, "p99_ms": 0.15, "error_rate_pct": 0.0,
        "throughput_rps": 0.10,
    })

    def compare(self, summary):
        """Compare ``summary`` with the baseline; flag regressions only.

        For latency and error rate, "worse" means higher; for throughput,
        "worse" means lower. Returns per-metric deltas and an overall verdict.
        """
        results = []
        for metric, tolerance in self.tolerances.items():
            base = self.baseline.get(metric)
            current = summary.get(metric)
            if base is None or current is None:
                continue
            if metric == "throughput_rps":
                change = (current - base) / base if base else 0.0
                regressed = change < -tolerance
            else:
                change = (current - base) / base if base else 0.0
                regressed = change > tolerance
            results.append({
                "metric": metric,
                "baseline": base,
                "current": current,
                "change_pct": round(100.0 * change, 2),
                "tolerance_pct": round(100.0 * tolerance, 2),
                "regressed": regressed,
            })
        return {
            "benchmark": self.name,
            "regressed": any(r["regressed"] for r in results),
            "comparisons": results,
        }
