"""Online performance monitoring: thresholds and baseline regression.

The monitor is what a team runs continuously: every new snapshot is
checked against per-metric thresholds and against a stored baseline,
and each check produces a named verdict. Threshold breaches are
reported as-is; a regression is only declared when a metric moves
beyond its tolerance AND the move is outside the baseline's noise
(checked here with a simple relative-change rule, matching
analysis.compare_windows).
"""
from .analysis import describe


class Threshold:
    def __init__(self, metric, warn, critical, higher_is_worse=True):
        self.metric = metric
        self.warn = warn
        self.critical = critical
        self.higher_is_worse = higher_is_worse

    def check(self, value):
        if self.higher_is_worse:
            if value >= self.critical:
                return "critical"
            if value >= self.warn:
                return "warning"
        else:
            if value <= self.critical:
                return "critical"
            if value <= self.warn:
                return "warning"
        return "ok"


class Monitor:
    def __init__(self, thresholds=None):
        self.thresholds = {t.metric: t for t in (thresholds or [])}

    def add_threshold(self, threshold):
        self.thresholds[threshold.metric] = threshold

    def check_snapshot(self, snapshot):
        """Check one C++ snapshot dict; returns {metric: (value, verdict)}."""
        results = {}
        for name, hist in snapshot.get("histograms", {}).items():
            threshold = self.thresholds.get(name)
            if threshold is None:
                continue
            results[name] = (hist["p95"], threshold.check(hist["p95"]))
        for name, value in snapshot.get("counters", {}).items():
            threshold = self.thresholds.get(name)
            if threshold is None:
                continue
            results[name] = (value, threshold.check(value))
        return results

    @staticmethod
    def check_regression(baseline_series, current_series, tolerance_pct=10.0):
        """Compare a current series against a baseline series.

        Returns a verdict dict. A regression needs BOTH a mean move
        beyond tolerance and at least 30 samples on each side — fewer
        samples is reported as inconclusive, not as a regression.
        """
        base, cur = describe(baseline_series), describe(current_series)
        if base["count"] < 30 or cur["count"] < 30:
            return {"verdict": "inconclusive: too few samples",
                    "baseline": base, "current": cur, "mean_change_pct": None}
        change = ((cur["mean"] - base["mean"]) / base["mean"] * 100.0
                  if base["mean"] else 0.0)
        if change > tolerance_pct:
            verdict = "regression"
        elif change < -tolerance_pct:
            verdict = "improvement"
        else:
            verdict = "no significant change"
        return {"verdict": verdict, "baseline": base, "current": cur,
                "mean_change_pct": change}
