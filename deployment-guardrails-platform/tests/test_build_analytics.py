"""Tests for build_analytics: flaky-test detection and stage timing.

The demo data in ci_runs.json is deterministic: 20 runs over four
services, two tests flaky at a 40% flake rate, one test broken on
every run, and the test stage the slowest by a wide margin.
"""

from pathlib import Path

import pytest

from deployment_guardrails import build_analytics as ba

ROOT = Path(__file__).resolve().parent.parent
RUNS = ba.load_ci_runs(ROOT / "ci_runs.json")


def test_load_ci_runs_count():
    assert len(RUNS) == 20
    assert all(r["run_id"].startswith("run-") for r in RUNS)


def test_load_rejects_non_list():
    bad = ROOT / "ci_runs_bad.json"
    bad.write_text('{"not": "a list"}')
    try:
        with pytest.raises(ValueError):
            ba.load_ci_runs(bad)
    finally:
        bad.unlink()


def test_flake_rates_match_hand_counts():
    stats = ba.test_stats(RUNS)
    assert stats["test_payment_retry"] == {
        "runs": 5,
        "passes": 3,
        "failures": 2,
        "flake_rate": 0.4,
    }
    assert stats["test_search_ranking"]["flake_rate"] == 0.4
    assert stats["test_billing_tax"]["flake_rate"] == 1.0
    assert stats["test_checkout_totals"]["flake_rate"] == 0.0


def test_flaky_tests_found_and_broken_excluded():
    flaky = ba.flaky_tests(ba.test_stats(RUNS))
    names = [t["name"] for t in flaky]
    assert names == ["test_payment_retry", "test_search_ranking"]
    # The always-failing test is broken, not flaky.
    assert "test_billing_tax" not in names
    # A test that always passes is never flaky.
    assert "test_checkout_totals" not in names


def test_broken_tests_found():
    broken = ba.broken_tests(ba.test_stats(RUNS))
    assert [t["name"] for t in broken] == ["test_billing_tax"]
    assert broken[0]["runs"] == 5


def test_flaky_thresholds_respected():
    stats = ba.test_stats(RUNS)
    # A 40% flake rate is flaky at the default 10% threshold but not
    # at a 50% threshold.
    assert len(ba.flaky_tests(stats, min_rate=0.5)) == 0
    assert len(ba.flaky_tests(stats, min_rate=0.1)) == 2
    # A test seen only once cannot be called flaky.
    assert ba.flaky_tests({"one-off": {"runs": 1, "passes": 0, "failures": 1, "flake_rate": 1.0}}) == []


def test_stage_summary_totals_and_shares():
    summary = ba.stage_summary(RUNS)
    assert summary["test"]["total_seconds"] == 5597.0
    assert summary["test"]["share_pct"] == 47.9
    assert summary["build"]["total_seconds"] == 3020.0
    assert summary["checkout"]["runs"] == 20
    total_share = sum(v["share_pct"] for v in summary.values())
    assert 99.5 <= total_share <= 100.5


def test_slowest_stage_is_test():
    assert ba.slowest_stage(ba.stage_summary(RUNS)) == "test"
    assert ba.slowest_stage({}) is None
    assert ba.slowest_stage({"test": {"total_seconds": 0}}) is None


def test_retry_minutes_recomputed_from_runs():
    stats = ba.test_stats(RUNS)
    wasted = ba.retry_minutes_wasted(RUNS, stats)
    # Every run with a failed test retries its test stage; 9 of the
    # 20 runs have a failure (2 search + 2 payment + 5 billing).
    failed_runs = sum(
        1
        for r in RUNS
        if any(t["status"] == "fail" for t in r["tests"])
    )
    assert failed_runs == 9
    assert wasted == 41.9


def test_rank_improvements_orders_by_minutes_saved():
    improvements = ba.rank_improvements(RUNS)
    assert improvements[0]["kind"] == "slow-stage"
    assert improvements[0]["name"] == "test"
    assert improvements[0]["estimated_minutes_saved"] == 18.7
    flaky = [i for i in improvements if i["kind"] == "flaky-test"]
    assert len(flaky) == 2
    assert all(i["estimated_minutes_saved"] == 9.3 for i in flaky)
    saved = [i["estimated_minutes_saved"] for i in improvements]
    assert saved == sorted(saved, reverse=True)


def test_empty_runs_do_not_crash():
    assert ba.test_stats([]) == {}
    assert ba.flaky_tests({}) == []
    assert ba.broken_tests({}) == []
    assert ba.slowest_stage(ba.stage_summary([])) is None
    assert ba.retry_minutes_wasted([], {}) == 0.0
    assert ba.rank_improvements([]) == []


def test_malformed_entries_are_tolerated():
    runs = [
        {"run_id": "r1", "stages": [{"name": "test", "seconds": 100}]},
        {"run_id": "r2", "tests": [{"name": "t1", "status": "skip"}]},
        {"run_id": "r3", "stages": [{"name": "unknown", "seconds": 5}]},
    ]
    assert ba.test_stats(runs) == {}
    assert ba.stage_summary(runs)["test"]["total_seconds"] == 100.0
