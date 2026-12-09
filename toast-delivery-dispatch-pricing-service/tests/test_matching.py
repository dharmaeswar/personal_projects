"""Tests for the real-time matching platform module."""
import copy

from delivery.matching import (
    FAIRNESS_FIRST, LATENCY_FIRST, Candidate, compare_policies, match_one,
    run_batch)


def _candidates():
    return [
        Candidate("drv-a", "downtown", eta_min=4, idle_min=25, rating=4.9,
                  active_matches=0, ml_score=0.9),
        Candidate("drv-b", "downtown", eta_min=2, idle_min=3, rating=4.5,
                  active_matches=1, ml_score=0.6),
        Candidate("drv-c", "downtown", eta_min=9, idle_min=45, rating=4.8,
                  active_matches=0, ml_score=0.8),
        Candidate("drv-d", "uptown", eta_min=3, idle_min=10, rating=4.7,
                  active_matches=0, ml_score=0.7),
    ]


def test_picks_lowest_score_in_zone():
    decision = match_one("req-1", "downtown", _candidates())
    assert decision.driver_id == "drv-a"  # high ML score + rating wins under latency-first
    assert decision.reason == "matched"
    assert decision.truncated is False


def test_offline_driver_never_matched():
    cands = _candidates()
    for c in cands:
        c.online = False
    decision = match_one("req-1", "downtown", cands)
    assert decision.driver_id is None
    assert decision.reason == "no eligible candidate in zone"


def test_other_zone_candidates_ignored():
    decision = match_one("req-1", "uptown", _candidates())
    assert decision.driver_id == "drv-d"


def test_idle_time_boost_changes_winner_under_fairness_policy():
    decision = match_one("req-1", "downtown", _candidates(),
                         weights=FAIRNESS_FIRST)
    # Long-idle drv-c (45 min) plus high rating beats drv-b under fairness weights.
    assert decision.driver_id == "drv-c"


def test_ml_score_pulls_decision():
    cands = [
        Candidate("drv-x", "downtown", eta_min=5, idle_min=5, rating=4.0, ml_score=0.95),
        Candidate("drv-y", "downtown", eta_min=3, idle_min=5, rating=4.0, ml_score=0.10),
    ]
    decision = match_one("req-1", "downtown", cands)
    assert decision.driver_id == "drv-x"


def test_invalid_ml_score_makes_candidate_ineligible():
    cands = [Candidate("drv-x", "downtown", eta_min=2, idle_min=5, rating=4.0, ml_score=1.5)]
    decision = match_one("req-1", "downtown", cands)
    assert decision.driver_id is None


def test_latency_budget_truncates_evaluation():
    many = [Candidate(f"drv-{i:02d}", "downtown", eta_min=i, idle_min=1,
                      rating=4.0) for i in range(50)]
    decision = match_one("req-1", "downtown", many, latency_budget_ms=0.2)
    assert decision.truncated is True
    assert decision.evaluated == 4  # 0.2 ms budget / 0.05 ms per candidate
    assert decision.driver_id is not None  # best of the evaluated wins


def test_tiny_budget_evaluates_nobody():
    many = _candidates()
    decision = match_one("req-1", "downtown", many, latency_budget_ms=0.01)
    assert decision.evaluated == 0
    assert decision.driver_id is None
    assert decision.truncated is True


def test_batch_match_rate_and_health():
    requests = [(f"req-{i}", "downtown") for i in range(6)]
    decisions, health = run_batch(requests, _candidates())
    assert health.requests == 6
    assert health.matched == 6
    assert health.match_rate == 1.0
    assert health.unassigned == 0
    assert health.avg_eta_min is not None


def test_batch_load_updates_across_requests():
    requests = [(f"req-{i}", "downtown") for i in range(6)]
    cands = _candidates()
    _, health = run_batch(requests, cands)
    # Load accumulates: no single driver takes all 6 once load penalty bites.
    assert max(health.matches_per_driver.values()) < 6
    assert health.fairness_spread >= 0


def test_batch_unassigned_when_zone_has_no_supply():
    requests = [("req-1", "nowhere")]
    _, health = run_batch(requests, _candidates())
    assert health.matched == 0
    assert health.unassigned == 1
    assert health.match_rate == 0.0


def test_bottleneck_zones_detected():
    requests = [(f"req-{i}", "downtown") for i in range(10)] + [("req-x", "uptown")]
    _, health = run_batch(requests, _candidates())
    assert "downtown" in health.bottleneck_zones()
    assert "uptown" not in health.bottleneck_zones()


def test_compare_policies_returns_both():
    requests = [(f"req-{i}", "downtown") for i in range(8)]
    result = compare_policies(requests, _candidates())
    assert set(result) == {"latency_first", "fairness_first"}
    assert result["latency_first"]["match_rate"] == 1.0
    assert result["fairness_first"]["match_rate"] == 1.0
    # Fairness-first trades ETA for idle time: it routes more work to the
    # long-idle driver, so its average ETA is higher (6.25 vs 4.5 min).
    assert (result["fairness_first"]["avg_eta_min"]
            > result["latency_first"]["avg_eta_min"])
    assert isinstance(result["fairness_first"]["fairness_spread"], int)


def test_tie_breaks_by_driver_id():
    cands = [
        Candidate("drv-b", "downtown", eta_min=5, idle_min=10, rating=4.5),
        Candidate("drv-a", "downtown", eta_min=5, idle_min=10, rating=4.5),
    ]
    decision = match_one("req-1", "downtown", cands)
    assert decision.driver_id == "drv-a"
