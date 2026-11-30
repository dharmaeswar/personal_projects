"""Tests for ml_platform.runtime_services: runtime console, release
management, serving-path guardrails (grounding / anomaly / drift), and
real-time + batch reconciliation. All data synthetic."""

import pytest

from ml_platform.runtime_services import (
    BatchFeatureJob,
    ConsoleError,
    EventStream,
    ReleaseManager,
    RuntimeConsole,
    ServingGuardrails,
    reconcile,
)


# --- Runtime console -------------------------------------------------------

def test_register_and_get():
    console = RuntimeConsole()
    dep = console.register("fraud-scorer", "model", "v3", owner="ai-studio")
    assert dep.stage == "dev"
    assert console.get("fraud-scorer") is dep


def test_register_rejects_bad_kind_and_duplicate():
    console = RuntimeConsole()
    with pytest.raises(ValueError):
        console.register("x", "service", "v1", owner="a")
    console.register("x", "agent", "v1", owner="a")
    with pytest.raises(ConsoleError):
        console.register("x", "agent", "v2", owner="a")


def test_promote_moves_one_stage_at_a_time():
    console = RuntimeConsole()
    console.register("agent-a", "agent", "v1", owner="ai-studio")
    assert console.promote("agent-a").stage == "staging"
    assert console.promote("agent-a").stage == "production"
    with pytest.raises(ConsoleError):
        console.promote("agent-a")  # already production


def test_retire_from_any_stage_and_cannot_promote_after():
    console = RuntimeConsole()
    console.register("old-model", "model", "v1", owner="a", stage="staging")
    assert console.retire("old-model").stage == "retired"
    with pytest.raises(ConsoleError):
        console.promote("old-model")


def test_list_by_stage_and_owner():
    console = RuntimeConsole()
    console.register("m1", "model", "v1", owner="alice")
    console.register("m2", "model", "v1", owner="bob", stage="production")
    console.register("a1", "agent", "v1", owner="alice", stage="production")
    assert {d.name for d in console.list_by_stage("production")} == {"m2", "a1"}
    assert {d.name for d in console.list_by_owner("alice")} == {"m1", "a1"}
    assert [d.name for d in console.production()] == ["m2", "a1"]


# --- Release management ----------------------------------------------------

def _production_console():
    console = RuntimeConsole()
    console.register("scorer", "model", "v2", owner="ai-studio", stage="production")
    return console


def test_release_canary_promote_and_abort():
    console = _production_console()
    manager = ReleaseManager(console)
    rel = manager.start_release("scorer", "v3", share=0.2)
    assert rel["candidate"] == "v3" and rel["previous_version"] == "v2"
    assert console.get("scorer").canary_share == 0.2
    manager.complete_release("scorer", approved=True)
    assert console.get("scorer").version == "v3"
    assert console.get("scorer").canary_share == 0.0


def test_release_abort_restores_previous_version():
    console = _production_console()
    manager = ReleaseManager(console)
    manager.start_release("scorer", "v3", share=0.1)
    manager.abort_release("scorer")
    assert console.get("scorer").version == "v2"
    assert console.get("scorer").canary_share == 0.0


def test_release_needs_production_and_approval():
    console = RuntimeConsole()
    console.register("dev-only", "model", "v1", owner="a")  # dev stage
    manager = ReleaseManager(console)
    with pytest.raises(ConsoleError):
        manager.start_release("dev-only", "v2")
    console = _production_console()
    manager = ReleaseManager(console)
    manager.start_release("scorer", "v3")
    with pytest.raises(ConsoleError):
        manager.complete_release("scorer", approved=False)
    with pytest.raises(ValueError):
        manager.start_release("scorer", "v4", share=0)  # already active + bad share


# --- Guardrails ------------------------------------------------------------

def test_grounding_blocks_ungrounded_claim():
    guard = ServingGuardrails()
    blocked = guard.check_grounding("agent-1", claimed_numbers=[7700.0, 42.0],
                                    evidence_numbers=[7700.0, 1400.0])
    assert blocked.allowed is False
    assert any("42.0" in r for r in blocked.reasons)
    assert guard.blocked() == [blocked]


def test_grounding_allows_fully_sourced_claims():
    guard = ServingGuardrails()
    ok = guard.check_grounding("agent-1", claimed_numbers=[7700.0, 1400.0],
                               evidence_numbers=[7700.0, 1400.0, 3.5])
    assert ok.allowed is True


def test_anomaly_flags_far_value_and_allows_normal_value():
    guard = ServingGuardrails()
    baseline = [10.0, 11.0, 9.0, 10.5, 10.2, 9.8, 10.1, 10.4, 9.9, 10.3]
    assert guard.check_anomaly("m1", 10.2, baseline).allowed is True
    flagged = guard.check_anomaly("m1", 25.0, baseline)
    assert flagged.allowed is False
    assert "z-score" in flagged.reasons[0]


def test_anomaly_with_constant_baseline():
    guard = ServingGuardrails()
    assert guard.check_anomaly("m1", 5.0, [5.0, 5.0, 5.0]).allowed is True
    assert guard.check_anomaly("m1", 6.0, [5.0, 5.0, 5.0]).allowed is False
    assert guard.check_anomaly("m1", 5.0, [5.0]).allowed is True  # too small to judge


def test_drift_flags_shifted_distribution():
    guard = ServingGuardrails()
    baseline = [float(v) for v in range(100)]
    stable = [float(v) for v in range(100)]
    assert guard.check_drift("m1", "income", baseline, stable).allowed is True
    shifted = [float(v + 80) for v in range(100)]
    flagged = guard.check_drift("m1", "income", baseline, shifted)
    assert flagged.allowed is False
    assert "PSI" in flagged.reasons[0]


def test_gate_blocks_when_any_check_fails():
    guard = ServingGuardrails()
    ok = guard.check_grounding("a1", [1.0], [1.0])
    bad = guard.check_anomaly("a1", 99.0, [1.0, 1.1, 0.9, 1.0, 1.05, 0.95, 1.02, 1.0, 0.98, 1.01])
    gate = guard.gate("a1", [ok, bad])
    assert gate.allowed is False
    assert gate.check == "gate"
    assert guard.gate("a1", [ok]).allowed is True


def test_audit_log_records_every_decision_in_order():
    guard = ServingGuardrails()
    guard.check_grounding("a1", [1.0], [1.0])
    guard.check_anomaly("a1", 1.0, [1.0, 1.1, 0.9, 1.0, 1.05, 0.95, 1.02, 1.0, 0.98, 1.01])
    guard.check_grounding("a2", [9.0], [1.0])
    assert [d.check for d in guard.audit_for("a1")] == ["grounding", "anomaly"]
    assert len(guard.audit_for("a2")) == 1
    assert len(guard.audit) == 3


# --- Real-time + batch -----------------------------------------------------

def _seeded_stream():
    stream = EventStream()
    for t in range(10):
        stream.append(t, {"amount": 100.0 + t})  # 100..109
    return stream


def test_stream_window_aggregate():
    stream = _seeded_stream()
    agg = stream.window_aggregate("amount", window_seconds=5, now=9)
    # window (4, 9]: t=5..9 -> 105..109, mean 107.0
    assert agg == {"count": 5, "mean": 107.0}
    assert stream.window_aggregate("missing", 5, now=9) == {"count": 0, "mean": None}


def test_batch_recompute_matches_stream_over_same_period():
    stream = _seeded_stream()
    batch = BatchFeatureJob(stream.events)
    stream_agg = stream.window_aggregate("amount", window_seconds=5, now=9)
    batch_agg = batch.aggregate("amount", start=5, end=9)
    assert reconcile(stream_agg, batch_agg)["match"] is True


def test_reconcile_reports_count_and_mean_mismatch():
    assert reconcile({"count": 5, "mean": 107.0},
                     {"count": 4, "mean": 107.0})["differences"] == [
        "count differs: stream 5 vs batch 4"]
    result = reconcile({"count": 5, "mean": 107.0}, {"count": 5, "mean": 108.5})
    assert result["match"] is False
    assert "mean differs" in result["differences"][0]


def test_batch_backfill_replays_from_offset():
    stream = _seeded_stream()
    batch = BatchFeatureJob(stream.events)
    full = batch.backfill("amount", start=0)
    assert full == {"count": 10, "mean": 104.5}
    partial = batch.backfill("amount", start=8)
    assert partial == {"count": 2, "mean": 108.5}


def test_stream_rejects_non_dict_payload():
    stream = EventStream()
    with pytest.raises(ValueError):
        stream.append(0, [1, 2, 3])
