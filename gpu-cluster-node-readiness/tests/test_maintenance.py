"""Tests for maintenance-window planning (cluster_readiness.maintenance)."""

from cluster_readiness import (
    ClusterSnapshot,
    MaintenanceWindow,
    NodeState,
    SchedulerState,
    plan_drain,
    render_window_plan,
)


def demo_snapshot() -> ClusterSnapshot:
    nodes = [
        NodeState("node-01", "idle"),
        NodeState("node-02", "allocated", running_jobs=2),
        NodeState("node-03", "down"),
        NodeState("node-04", "drained"),
    ]
    return ClusterSnapshot("demo", nodes, SchedulerState())


def test_friday_evening_window_allowed():
    window = MaintenanceWindow("Friday", 18, 4)
    assert window.is_allowed()
    assert window.end_hour == 22


def test_friday_afternoon_window_rejected():
    window = MaintenanceWindow("Friday", 14, 2)
    assert not window.is_allowed()
    assert any("17:00" in p for p in window.rule_problems())


def test_saturday_morning_window_allowed():
    window = MaintenanceWindow("Saturday", 8, 3)
    assert window.is_allowed()


def test_saturday_afternoon_window_rejected():
    window = MaintenanceWindow("Saturday", 10, 4)
    assert not window.is_allowed()
    assert any("12:00" in p for p in window.rule_problems())


def test_other_day_rejected():
    window = MaintenanceWindow("Wednesday", 18, 2)
    assert not window.is_allowed()
    assert any("Wednesday" in p for p in window.rule_problems())


def test_zero_duration_rejected():
    window = MaintenanceWindow("Friday", 18, 0)
    assert not window.is_allowed()


def test_plan_drain_orders_idle_first():
    window = MaintenanceWindow(
        "Friday", 18, 4,
        nodes=["node-02", "node-03", "node-01", "node-04"],
    )
    steps = plan_drain(demo_snapshot(), window)
    actions = [(s.node, s.action) for s in steps]
    assert actions == [
        ("node-01", "drain"),
        ("node-02", "drain-jobs-first"),
        ("node-03", "skip"),
        ("node-04", "skip"),
    ]


def test_plan_drain_flags_running_jobs():
    window = MaintenanceWindow("Friday", 18, 4, nodes=["node-02"])
    steps = plan_drain(demo_snapshot(), window)
    assert steps[0].action == "drain-jobs-first"
    assert "2 running job(s)" in steps[0].reason


def test_plan_drain_reports_unknown_node():
    window = MaintenanceWindow("Friday", 18, 4, nodes=["node-99"])
    steps = plan_drain(demo_snapshot(), window)
    assert steps[0].action == "skip"
    assert "not in snapshot" in steps[0].reason


def test_render_window_plan_names_rule_problem():
    window = MaintenanceWindow("Friday", 14, 2, nodes=["node-01"])
    text = render_window_plan(window, plan_drain(demo_snapshot(), window))
    assert "Friday 14:00" in text
    assert "17:00" in text
    assert "node-01" in text
