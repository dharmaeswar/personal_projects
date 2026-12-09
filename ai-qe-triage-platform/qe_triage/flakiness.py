"""Flakiness detection over run history.

A test is flaky when it both passes and fails inside the window: a test
that always fails is a real regression, a test that always passes is
healthy. The flake rate is the minority outcome's share of runs, so a
test failing 1 of 6 runs scores 1/6 and a test failing 3 of 6 scores 3/6.
"""

MIN_RUNS = 5
FLAKE_THRESHOLD = 0.2


def per_test_history(flat_results):
    """{test_name: [status, ...]} in run order from flat results."""
    history = {}
    for row in flat_results:
        history.setdefault(row["test"], []).append(row["status"])
    return history


def flake_rate(statuses):
    """Minority-outcome share; 0.0 when the test never changes outcome."""
    if not statuses:
        return 0.0
    passes = statuses.count("pass")
    fails = statuses.count("fail")
    return min(passes, fails) / len(statuses)


def is_flaky(statuses, min_runs=MIN_RUNS, threshold=FLAKE_THRESHOLD):
    """True when the test has enough runs and a flake rate at threshold."""
    if len(statuses) < min_runs:
        return False
    return flake_rate(statuses) >= threshold


def flake_report(flat_results, min_runs=MIN_RUNS, threshold=FLAKE_THRESHOLD):
    """One row per test: runs, passes, fails, flake rate, flaky flag.

    Rows sort by flake rate descending, then test name, so the worst
    offenders come first.
    """
    rows = []
    for test, statuses in per_test_history(flat_results).items():
        rate = flake_rate(statuses)
        rows.append(
            {
                "test": test,
                "runs": len(statuses),
                "passes": statuses.count("pass"),
                "fails": statuses.count("fail"),
                "flake_rate": round(rate, 3),
                "flaky": is_flaky(statuses, min_runs, threshold),
            }
        )
    rows.sort(key=lambda r: (-r["flake_rate"], r["test"]))
    return rows
