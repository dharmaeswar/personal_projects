from datetime import datetime, timedelta, timezone

import pytest

from bizhub.implementation_ops import ImplementationOps, OpsError, authorize_tool_call


class Clock:
    def __init__(self):
        self.t = datetime(2026, 12, 21, tzinfo=timezone.utc)

    def __call__(self):
        return self.t

    def advance(self, days):
        self.t += timedelta(days=days)


@pytest.fixture()
def ops():
    return ImplementationOps(clock=Clock())


def test_create_requires_customer_and_owner(ops):
    with pytest.raises(OpsError) as e:
        ops.create("", "lead")
    assert e.value.status == 422


def test_full_workflow_to_live_records_time_to_value(ops):
    a = ops.create("Synthetic Lender A", "lead", target_days=30)
    ops._clock.advance(12)
    for _ in range(4):
        view = ops.advance(a["id"])
    assert view["stage"] == "LIVE"
    assert view["time_to_value_days"] == 12.0


def test_stage_skipping_is_rejected(ops):
    a = ops.create("Synthetic Lender A", "lead")
    with pytest.raises(OpsError) as e:
        ops.advance(a["id"], to_stage="LIVE")
    assert e.value.status == 409


def test_block_and_resume_round_trip(ops):
    a = ops.create("Synthetic Lender A", "lead")
    ops.advance(a["id"])
    assert ops.block(a["id"], "waiting on data")["stage"] == "BLOCKED"
    with pytest.raises(OpsError):
        ops.advance(a["id"])
    assert ops.resume(a["id"])["stage"] == "CONFIGURE"


def test_metrics_hours_saved_adoption_and_at_risk(ops):
    a = ops.create("Synthetic Lender A", "lead", target_days=10,
                   manual_minutes_per_task=30)
    b = ops.create("Synthetic Lender B", "lead", target_days=30,
                   manual_minutes_per_task=30)
    ops.record_automated_task(a["id"], "user-1", count=10)
    ops.record_automated_task(b["id"], "user-2", count=4)
    ops._clock.advance(11)
    m = ops.metrics()
    assert m["manual_hours_saved"] == 7.0  # 14 tasks x 30 min
    assert m["active_tool_users"] == 2
    assert m["at_risk_ids"] == [a["id"]]


def test_sync_is_idempotent_on_key(ops):
    a = ops.create("Synthetic Lender A", "lead")
    calls = []
    transport = lambda p: calls.append(p) or {"ok": True}
    first = ops.sync_external(a["id"], "k1", {"x": 1}, transport)
    replay = ops.sync_external(a["id"], "k1", {"x": 1}, transport)
    assert first["status"] == "synced" and replay["replayed"] is True
    assert len(calls) == 1


def test_sync_retries_then_succeeds(ops):
    a = ops.create("Synthetic Lender A", "lead")
    attempts = {"n": 0}

    def flaky(payload):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise ConnectionError("transient")
        return {"ok": True}

    result = ops.sync_external(a["id"], "k2", {}, flaky)
    assert result["status"] == "synced" and result["attempts"] == 3


def test_sync_dead_letters_after_max_attempts(ops):
    a = ops.create("Synthetic Lender A", "lead")

    def down(payload):
        raise ConnectionError("down")

    result = ops.sync_external(a["id"], "k3", {"x": 2}, down, max_attempts=2)
    assert result["status"] == "dead_lettered"
    assert ops.metrics()["dead_letters"] == 1
    assert ops.dead_letters[0]["payload"] == {"x": 2}


def test_unknown_onboarding_is_404(ops):
    with pytest.raises(OpsError) as e:
        ops.advance(999)
    assert e.value.status == 404


def test_agent_tool_gate_read_write_and_unknown():
    assert authorize_tool_call("get_metrics")["allowed"] is True
    assert authorize_tool_call("advance_stage")["allowed"] is False
    assert authorize_tool_call("advance_stage", approved=True)["allowed"] is True
    assert authorize_tool_call("delete_everything")["allowed"] is False
