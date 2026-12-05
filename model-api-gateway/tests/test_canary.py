"""Tests for the canary rollout controller (gateway/canary.py)."""

import pytest

from gateway.canary import CanaryRollout, HealthGate


def _healthy():
    return HealthGate(error_rate=0.002, p95_latency_ms=210, accuracy=0.97)


def test_rollout_promotes_5_25_100_on_healthy_gates():
    rollout = CanaryRollout("gateway-2.4.0")
    assert rollout.start() == 0.05
    assert rollout.advance(_healthy()) is True
    assert rollout.traffic_fraction() == 0.25
    assert rollout.advance(_healthy()) is True
    assert rollout.traffic_fraction() == 1.0
    assert rollout.advance(_healthy()) is True
    assert rollout.is_complete()
    assert [h["event"] for h in rollout.history] == [
        "start", "advance", "advance", "complete"]


def test_rollout_rolls_back_on_error_spike():
    rollout = CanaryRollout("gateway-2.4.0")
    rollout.start()
    bad = HealthGate(error_rate=0.05, p95_latency_ms=200, accuracy=0.97)
    assert rollout.advance(bad) is False
    assert rollout.rolled_back
    assert rollout.traffic_fraction() == 0.0
    assert "error rate" in rollout.rollback_reason
    assert rollout.history[-1]["event"] == "rollback"


def test_rollout_rolls_back_on_latency_breach():
    rollout = CanaryRollout("gateway-2.4.0")
    rollout.start()
    slow = HealthGate(error_rate=0.001, p95_latency_ms=900, accuracy=0.97)
    assert rollout.advance(slow) is False
    assert "latency" in rollout.rollback_reason


def test_rollout_rolls_back_on_accuracy_dip():
    rollout = CanaryRollout("gateway-2.4.0")
    rollout.start()
    weak = HealthGate(error_rate=0.001, p95_latency_ms=200, accuracy=0.80)
    assert rollout.advance(weak) is False
    assert "accuracy" in rollout.rollback_reason


def test_manual_rollback_stops_traffic():
    rollout = CanaryRollout("gateway-2.4.0")
    rollout.start()
    rollout.advance(_healthy())
    assert rollout.rollback("operator halted the deploy") is True
    assert rollout.rolled_back
    assert rollout.traffic_fraction() == 0.0


def test_advance_before_start_raises():
    with pytest.raises(RuntimeError):
        CanaryRollout("gateway-2.4.0").advance(_healthy())
