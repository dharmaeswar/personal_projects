"""Run-history anomaly detection: flaky and slow tests, predicted failures.

Input is a list of run records, one per test per run::

    {"test": "tests/test_plans_api.py::test_list", "passed": True,
     "duration": 0.12, "run": "2026-12-01T09:00:00"}

``analyze`` returns a dict with three lists:

- ``flaky`` — tests that passed and failed across the window (failure
  rate strictly between 0 and 1). These are the tests a human should
  quarantine first.
- ``slow_drift`` — tests whose mean duration in the recent half of the
  window is at least 1.5x their mean in the earlier half.
- ``predicted_failures`` — tests whose failure rate over the last
  three runs is at least 0.5, i.e. the next run is more likely than
  not to fail. A plain, explainable predictor: no model, just counts.

All thresholds are arguments, so a CI job can tighten or loosen them.
"""
from collections import defaultdict


def _group_by_test(records):
    by_test = defaultdict(list)
    for record in records:
        by_test[record["test"]].append(record)
    for test in by_test:
        by_test[test].sort(key=lambda r: r.get("run", ""))
    return by_test


def analyze(records, min_runs=3, drift_factor=1.5, predict_window=3,
            predict_rate=0.5):
    """Analyze run history. Returns {flaky, slow_drift, predicted_failures}."""
    by_test = _group_by_test(records)
    flaky = []
    slow_drift = []
    predicted = []
    for test, runs in sorted(by_test.items()):
        if len(runs) < min_runs:
            continue
        failures = sum(1 for r in runs if not r["passed"])
        rate = failures / len(runs)
        if 0 < rate < 1:
            flaky.append({
                "test": test,
                "failure_rate": round(rate, 3),
                "runs": len(runs),
            })
        half = max(1, len(runs) // 2)
        early = runs[:half]
        recent = runs[half:]
        early_mean = sum(r["duration"] for r in early) / len(early)
        recent_mean = sum(r["duration"] for r in recent) / len(recent)
        if early_mean > 0 and recent_mean >= drift_factor * early_mean:
            slow_drift.append({
                "test": test,
                "early_mean_s": round(early_mean, 3),
                "recent_mean_s": round(recent_mean, 3),
                "factor": round(recent_mean / early_mean, 2),
            })
        tail = runs[-predict_window:]
        tail_rate = sum(1 for r in tail if not r["passed"]) / len(tail)
        if tail_rate >= predict_rate:
            predicted.append({
                "test": test,
                "recent_failure_rate": round(tail_rate, 3),
                "runs_considered": len(tail),
            })
    return {
        "flaky": flaky,
        "slow_drift": slow_drift,
        "predicted_failures": predicted,
    }


def report(analysis):
    """Render the analysis as a short plain-text report."""
    lines = []
    for section, label in (
        ("flaky", "flaky tests"),
        ("slow_drift", "slow tests (duration drift)"),
        ("predicted_failures", "predicted failures"),
    ):
        items = analysis[section]
        lines.append(f"{label}: {len(items)}")
        for item in items:
            detail = ", ".join(f"{k}={v}" for k, v in item.items()
                               if k != "test")
            lines.append(f"  {item['test']} ({detail})")
    return "\n".join(lines)
