"""Tests for infra_analytics (Amazon SysDE I CIAT 10634707, Dec 22, 2026)."""

import pytest

from data_platform_operations.infra_analytics import (
    PlanStore,
    RackEvent,
    capacity_rollup,
    ingest_events,
    logistics_backlog,
)

NOW = 100_000  # synthetic epoch minutes


def ev(event_id, site="iad-1", rack="r-1", kind="install",
       event_ts=NOW - 60, capacity=2.0):
    return RackEvent(event_id, site, rack, kind, event_ts, event_ts + 5, capacity)


def test_ingest_accepts_clean_events_in_order():
    result = ingest_events([ev("e1"), ev("e2", rack="r-2")], now_ts=NOW)
    assert [e.event_id for e in result["accepted"]] == ["e1", "e2"]
    assert result["quarantined"] == []
    assert result["accepted_count"] == 2


def test_ingest_quarantines_incomplete_events_with_reasons():
    bad = RackEvent("", "", "", "teleport", NOW - 60, NOW - 55, 0.0)
    result = ingest_events([bad], now_ts=NOW)
    assert result["accepted_count"] == 0
    reasons = " ".join(result["quarantined"][0]["reasons"])
    assert "missing event_id" in reasons
    assert "missing site" in reasons
    assert "unknown event_type" in reasons


def test_ingest_duplicate_gate_within_and_across_batches():
    first = ingest_events([ev("e1"), ev("e1", rack="r-9")], now_ts=NOW)
    assert first["accepted_count"] == 1
    assert "duplicate" in first["quarantined"][0]["reasons"][0]
    # Re-delivery in a later batch is idempotent via seen ids.
    second = ingest_events([ev("e1")], now_ts=NOW,
                           seen_event_ids=first["seen_event_ids"])
    assert second["accepted_count"] == 0
    assert second["quarantined_count"] == 1


def test_ingest_stale_and_future_gate():
    stale = ev("old", event_ts=NOW - 2 * 24 * 60)
    future = ev("future", event_ts=NOW + 10)
    result = ingest_events([stale, future], now_ts=NOW,
                           stale_after_minutes=24 * 60)
    assert result["accepted_count"] == 0
    reasons = [" ".join(q["reasons"]) for q in result["quarantined"]]
    assert "stale" in reasons[0]
    assert "future" in reasons[1]
    with pytest.raises(ValueError):
        ingest_events([], now_ts=NOW, stale_after_minutes=-1)


def test_capacity_rollup_by_site():
    events = [
        ev("e1", site="iad-1", kind="install", capacity=2.0),
        ev("e2", site="iad-1", rack="r-2", kind="install", capacity=2.0),
        ev("e3", site="iad-1", rack="r-3", kind="decom", capacity=1.0),
        ev("e4", site="iad-1", rack="r-4", kind="repair", capacity=0.0),
        ev("e5", site="ord-1", rack="r-5", kind="install", capacity=4.0),
    ]
    rollup = capacity_rollup(events, site_capacity={"iad-1": 30.0})
    iad = rollup["iad-1"]
    assert (iad["installs"], iad["decoms"], iad["repairs"]) == (2, 1, 1)
    assert iad["net_racks"] == 1
    assert iad["net_capacity_units"] == 3.0
    assert iad["repair_share"] == 0.25
    assert iad["utilization_of_site_capacity"] == 0.1
    assert rollup["ord-1"]["net_capacity_units"] == 4.0
    assert "utilization_of_site_capacity" not in rollup["ord-1"]
    assert capacity_rollup([]) == {}


def test_logistics_backlog_planned_vs_completed():
    events = [ev("e1", site="iad-1"), ev("e2", site="iad-1", rack="r-2"),
              ev("e3", site="ord-1", rack="r-3", kind="repair", capacity=0.0)]
    backlog = logistics_backlog({"iad-1": 5, "ord-1": 2}, events)
    assert backlog["iad-1"] == {"planned_installs": 5, "completed_installs": 2,
                                 "remaining": 3, "completion_pct": 40.0}
    # Repairs do not count as completed installs.
    assert backlog["ord-1"]["completed_installs"] == 0
    assert backlog["ord-1"]["remaining"] == 2


def make_store():
    store = PlanStore()
    store.create_plan(
        "q1-plan",
        [{"week": 1, "site": "iad-1", "installs": 10, "decoms": 2, "repairs": 1},
         {"week": 2, "site": "iad-1", "installs": 8, "decoms": 0, "repairs": 1}],
        author="planner-a", reason="initial Q1 plan",
    )
    return store


def test_plan_create_and_approve_publishes_schedule():
    store = make_store()
    assert store.schedule("q1-plan") is None  # draft is not published
    store.approve("q1-plan", 1, approver="lead-b")
    schedule = store.schedule("q1-plan")
    assert [r["week"] for r in schedule] == [1, 2]
    assert store.versions("q1-plan")[0]["status"] == "approved"
    with pytest.raises(ValueError):
        store.create_plan("q1-plan", [{"week": 1, "site": "x"}],
                          author="a", reason="dup")
    with pytest.raises(ValueError):
        store.approve("q1-plan", 1, approver="lead-b")  # already approved


def test_plan_override_creates_draft_then_supersedes_on_approve():
    store = make_store()
    store.approve("q1-plan", 1, approver="lead-b")
    v2 = store.add_override(
        "q1-plan", {"week": 2, "site": "iad-1", "installs": 12},
        author="planner-a", reason="extra capacity pull-in",
    )
    assert v2.version == 2 and v2.status == "draft"
    # Unapproved override does not change the published schedule.
    assert store.schedule("q1-plan")[1]["installs"] == 8
    store.approve("q1-plan", 2, approver="lead-b")
    assert store.schedule("q1-plan")[1]["installs"] == 12
    statuses = {v["version"]: v["status"] for v in store.versions("q1-plan")}
    assert statuses == {1: "superseded", 2: "approved"}


def test_plan_override_new_week_and_diff():
    store = make_store()
    store.add_override("q1-plan",
                       {"week": 3, "site": "ord-1", "installs": 4},
                       author="planner-a", reason="new site ramp")
    changes = store.diff("q1-plan", 1, 2)
    assert len(changes) == 1
    assert changes[0]["week"] == 3 and changes[0]["from"] is None
    assert changes[0]["to"]["installs"] == 4
    assert store.diff("q1-plan", 1, 1) == []
    with pytest.raises(KeyError):
        store.diff("q1-plan", 1, 99)


def test_plan_change_log_is_append_only_audit():
    store = make_store()
    store.approve("q1-plan", 1, approver="lead-b")
    store.add_override("q1-plan", {"week": 1, "site": "iad-1", "repairs": 3},
                       author="planner-a", reason="repair surge")
    log = store.change_log("q1-plan")
    assert [r["action"] for r in log] == ["create", "approve", "override"]
    assert [r["seq"] for r in log] == [1, 2, 3]
    assert log[1]["actor"] == "lead-b"
    assert store.change_log("no-such-plan") == []


def test_plan_validation_rejects_bad_entries_and_unknown_plan():
    store = PlanStore()
    with pytest.raises(ValueError):
        store.create_plan("p", [], author="a", reason="empty")
    with pytest.raises(ValueError):
        store.create_plan("p", [{"week": 0, "site": "iad-1"}],
                          author="a", reason="bad week")
    with pytest.raises(ValueError):
        store.create_plan("p", [{"week": 1, "site": "iad-1", "installs": -1}],
                          author="a", reason="negative")
    with pytest.raises(KeyError):
        store.schedule("missing")
    store.create_plan("p", [{"week": 1, "site": "iad-1", "installs": 1}],
                      author="a", reason="ok")
    with pytest.raises(ValueError):
        store.add_override("p", {"week": 1, "site": "iad-1", "installs": -2},
                           author="a", reason="bad override")


def test_plan_versions_are_immutable_snapshots():
    store = make_store()
    store.add_override("q1-plan", {"week": 1, "site": "iad-1", "installs": 99},
                       author="planner-a", reason="spike")
    # Version 1 entries are untouched by the override.
    changes = store.diff("q1-plan", 1, 2)
    assert changes[0]["from"]["installs"] == 10
    assert changes[0]["to"]["installs"] == 99
    # Mutating a returned schedule does not corrupt the store.
    store.approve("q1-plan", 1, approver="lead-b")
    schedule = store.schedule("q1-plan")
    schedule[0]["installs"] = -1000
    assert store.schedule("q1-plan")[0]["installs"] == 10
