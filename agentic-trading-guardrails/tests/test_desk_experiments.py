"""Tests for the desk experiment registry / promotion gate (Citi FDE)."""

import pytest

from trading_guardrails.desk_experiments import (
    DeskExperimentService, ExperimentError)


def make_running(service=None):
    svc = service or DeskExperimentService()
    exp_id = svc.create("Mortgage Trading", "spread-pricing-agent",
                        "Agent pre-checks cut held orders")
    svc.start(exp_id)
    return svc, exp_id


def fill_runs(svc, exp_id, allowed=18, held=1, denied=1, latency=500.0):
    for _ in range(allowed):
        svc.record_run(exp_id, "ALLOWED", latency, 100_000.0)
    for _ in range(held):
        svc.record_run(exp_id, "HELD", latency, 250_000.0)
    for _ in range(denied):
        svc.record_run(exp_id, "DENIED", latency, 0.0)


def test_lifecycle_draft_to_running_and_ids():
    svc = DeskExperimentService()
    first = svc.create("Credit Trading", "agent-a", "h1")
    second = svc.create("Mortgage Trading", "agent-b", "h2")
    assert (first, second) == ("EXP-0001", "EXP-0002")
    assert svc.summary(first)["state"] == "DRAFT"
    assert svc.start(first) == "RUNNING"
    with pytest.raises(ExperimentError):
        svc.start(first)  # cannot start twice


def test_create_requires_all_fields():
    svc = DeskExperimentService()
    with pytest.raises(ExperimentError):
        svc.create("", "agent", "hypothesis")


def test_runs_only_while_running_and_validated():
    svc = DeskExperimentService()
    exp_id = svc.create("Mortgage Trading", "agent", "h")
    with pytest.raises(ExperimentError):
        svc.record_run(exp_id, "ALLOWED", 100.0, 1_000.0)  # still DRAFT
    svc.start(exp_id)
    with pytest.raises(ExperimentError):
        svc.record_run(exp_id, "MAYBE", 100.0, 1_000.0)
    with pytest.raises(ExperimentError):
        svc.record_run(exp_id, "ALLOWED", -1.0, 1_000.0)
    assert svc.record_run(exp_id, "ALLOWED", 100.0, 1_000.0) == 1


def test_summary_rates_percentiles_and_notional():
    svc, exp_id = make_running()
    fill_runs(svc, exp_id, allowed=18, held=1, denied=1, latency=500.0)
    svc.record_run(exp_id, "ALLOWED", 5_000.0, 50_000.0)  # slow outlier
    s = svc.summary(exp_id)
    assert s["runs"] == 21
    assert (s["allowed"], s["held"], s["denied"]) == (19, 1, 1)
    assert s["blocked_rate"] == pytest.approx(2 / 21)
    assert s["p50_latency_ms"] == 500.0
    assert s["p95_latency_ms"] == 500.0  # nearest-rank: 20th of 21
    assert s["total_notional"] == 18 * 100_000.0 + 250_000.0 + 50_000.0


def test_promotion_blocked_until_all_gates_clear():
    svc, exp_id = make_running()
    blockers = svc.promotion_blockers(exp_id)
    assert any("runs" in b for b in blockers)
    assert any("risk sign-off" in b for b in blockers)
    result = svc.promote(exp_id)
    assert result["promoted"] is False
    assert svc.summary(exp_id)["state"] == "RUNNING"  # unchanged


def test_promotion_succeeds_when_gates_clear():
    svc, exp_id = make_running()
    fill_runs(svc, exp_id)  # 20 runs, blocked rate 0.10, p95 500ms
    svc.record_risk_signoff(exp_id)
    assert svc.promotion_blockers(exp_id) == []
    assert svc.promote(exp_id) == {"promoted": True, "blockers": []}
    assert svc.summary(exp_id)["state"] == "PROMOTED"
    with pytest.raises(ExperimentError):
        svc.record_run(exp_id, "ALLOWED", 100.0, 1_000.0)


def test_promotion_blocked_by_blocked_rate_and_latency():
    svc, exp_id = make_running()
    fill_runs(svc, exp_id, allowed=10, held=6, denied=4, latency=9_000.0)
    svc.record_risk_signoff(exp_id)
    blockers = svc.promotion_blockers(exp_id)
    assert any("held+denied rate" in b for b in blockers)
    assert any("p95 latency" in b for b in blockers)
    assert svc.promote(exp_id)["promoted"] is False


def test_kill_switch_stops_runs_and_promotion():
    svc, exp_id = make_running()
    fill_runs(svc, exp_id)
    svc.record_risk_signoff(exp_id)
    assert svc.kill(exp_id) == "KILLED"
    with pytest.raises(ExperimentError):
        svc.record_run(exp_id, "ALLOWED", 100.0, 1_000.0)
    assert svc.promote(exp_id)["promoted"] is False
    with pytest.raises(ExperimentError):
        svc.kill(exp_id)  # already terminal


def test_reject_and_unknown_experiment():
    svc, exp_id = make_running()
    assert svc.reject(exp_id) == "REJECTED"
    with pytest.raises(ExperimentError):
        svc.summary("EXP-9999")
