"""Tests for canary serving: staged rollout with latency/error gates."""

import pytest

from inference_optimizer.canary_serving import (
    STAGES,
    CanaryRollout,
    compare_versions,
    route,
)
from inference_optimizer.serving_monitor import LatencySLO

SLO = LatencySLO(p50_ms=40.0, p95_ms=80.0, p99_ms=120.0)
GOOD_LATENCIES = [22.0 + (i % 9) for i in range(100)]
SLOW_LATENCIES = [90.0 + (i % 9) for i in range(100)]


def test_route_is_deterministic():
    assert route("req-1", 0.25) == route("req-1", 0.25)
    assert route("req-1", 0.0) == "stable"
    assert route("req-1", 1.0) == "candidate"


def test_route_share_matches_fraction():
    routed = sum(1 for i in range(2000)
                 if route(f"req-{i}", 0.25) == "candidate")
    assert 400 <= routed <= 600  # ~25% of 2000, deterministic hash


def test_route_rejects_bad_fraction():
    with pytest.raises(ValueError):
        route("req-1", 1.5)


def test_stages_are_5_25_100():
    assert STAGES == (0.05, 0.25, 1.0)


def test_rollout_starts_at_5_percent():
    rollout = CanaryRollout("m", "1", SLO)
    assert rollout.traffic_share == 0.05
    assert rollout.stage == "5%"


def test_rollout_advances_on_good_gate():
    rollout = CanaryRollout("m", "1", SLO)
    advanced, _ = rollout.advance(GOOD_LATENCIES, 0.004)
    assert advanced
    assert rollout.traffic_share == 0.25


def test_rollout_reaches_100_percent():
    rollout = CanaryRollout("m", "1", SLO)
    rollout.advance(GOOD_LATENCIES, 0.004)
    rollout.advance(GOOD_LATENCIES, 0.004)
    assert rollout.is_fully_rolled_out
    assert rollout.traffic_share == 1.0
    advanced, reason = rollout.advance(GOOD_LATENCIES, 0.004)
    assert not advanced
    assert "already at 100%" in reason


def test_rollout_holds_on_slow_latency():
    rollout = CanaryRollout("m", "1", SLO)
    advanced, reason = rollout.advance(SLOW_LATENCIES, 0.001)
    assert not advanced
    assert "latency SLO breached" in reason
    assert rollout.traffic_share == 0.05


def test_rollout_holds_on_high_error_rate():
    rollout = CanaryRollout("m", "1", SLO)
    advanced, reason = rollout.advance(GOOD_LATENCIES, 0.05)
    assert not advanced
    assert "error rate" in reason


def test_rollback_sends_all_traffic_to_stable():
    rollout = CanaryRollout("m", "1", SLO)
    rollout.advance(GOOD_LATENCIES, 0.004)
    assert rollout.rollback() == "rolled back to stable"
    assert rollout.traffic_share == 0.0
    assert rollout.stage == "rolled-back"
    advanced, reason = rollout.advance(GOOD_LATENCIES, 0.004)
    assert not advanced


def test_compare_versions_ships_faster_candidate():
    result = compare_versions([30.0] * 50, [20.0] * 50, SLO)
    assert result["verdict"] == "ship"
    assert result["candidate_p95_ms"] == 20.0


def test_compare_versions_holds_slower_candidate():
    result = compare_versions([20.0] * 50, [30.0] * 50, SLO)
    assert result["verdict"] == "hold"
    assert "slower than stable" in result["reason"]


def test_compare_versions_holds_slo_breach():
    result = compare_versions([20.0] * 50, SLOW_LATENCIES, SLO)
    assert result["verdict"] == "hold"
    assert "breaches the SLO" in result["reason"]
