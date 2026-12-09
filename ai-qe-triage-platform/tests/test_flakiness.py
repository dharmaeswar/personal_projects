from qe_triage.flakiness import flake_rate, flake_report, is_flaky, per_test_history


def _flat():
    return [
        {"test": "a", "run_id": "r1", "status": "pass"},
        {"test": "a", "run_id": "r2", "status": "fail"},
        {"test": "a", "run_id": "r3", "status": "pass"},
        {"test": "a", "run_id": "r4", "status": "fail"},
        {"test": "a", "run_id": "r5", "status": "pass"},
        {"test": "b", "run_id": "r1", "status": "fail"},
        {"test": "b", "run_id": "r2", "status": "fail"},
        {"test": "b", "run_id": "r3", "status": "fail"},
        {"test": "b", "run_id": "r4", "status": "fail"},
        {"test": "b", "run_id": "r5", "status": "fail"},
        {"test": "c", "run_id": "r1", "status": "pass"},
        {"test": "c", "run_id": "r2", "status": "pass"},
    ]


def test_flake_rate_is_minority_share():
    assert flake_rate(["pass", "fail", "pass", "fail", "pass"]) == 0.4
    assert flake_rate(["fail"] * 5) == 0.0
    assert flake_rate([]) == 0.0


def test_is_flaky_needs_min_runs_and_threshold():
    assert is_flaky(["pass", "fail", "pass", "fail", "pass"]) is True
    assert is_flaky(["pass", "fail"]) is False  # too few runs
    assert is_flaky(["pass"] * 5) is False
    assert is_flaky(["pass", "pass", "pass", "pass", "fail"], threshold=0.25) is False


def test_per_test_history_groups_in_order():
    hist = per_test_history(_flat())
    assert hist["a"] == ["pass", "fail", "pass", "fail", "pass"]
    assert hist["b"] == ["fail"] * 5


def test_flake_report_flags_only_the_flaky_test():
    rows = flake_report(_flat())
    by_test = {r["test"]: r for r in rows}
    assert by_test["a"]["flaky"] is True
    assert by_test["a"]["flake_rate"] == 0.4
    assert by_test["b"]["flaky"] is False
    assert by_test["c"]["flaky"] is False  # too few runs
    assert rows[0]["test"] == "a"  # worst flake rate first


def test_flake_report_counts_are_exact():
    rows = flake_report(_flat())
    by_test = {r["test"]: r for r in rows}
    assert (by_test["a"]["passes"], by_test["a"]["fails"], by_test["a"]["runs"]) == (3, 2, 5)
    assert (by_test["b"]["passes"], by_test["b"]["fails"], by_test["b"]["runs"]) == (0, 5, 5)
