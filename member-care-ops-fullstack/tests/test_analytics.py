"""Analytics tests: risk bands, throughput series, overdue tasks."""

import pytest

from care_ops import analytics, store


@pytest.fixture
def conn():
    c = store.connect(":memory:")
    for i, score in enumerate([18, 32, 45, 61, 74, 83]):
        store.create_member(c, {
            "name": f"Member {i}", "age": 50, "plan": "PPO",
            "risk_score": score, "conditions": [], "enrolled_on": "2024-01-01",
        })
    return c


def test_risk_band_boundaries():
    assert analytics.risk_band(0) == "low"
    assert analytics.risk_band(39) == "low"
    assert analytics.risk_band(40) == "moderate"
    assert analytics.risk_band(69) == "moderate"
    assert analytics.risk_band(70) == "high"
    assert analytics.risk_band(100) == "high"
    with pytest.raises(ValueError):
        analytics.risk_band(101)


def test_member_risk_summary(conn):
    summary = analytics.member_risk_summary(conn)
    assert summary["total_members"] == 6
    assert summary["bands"]["low"]["count"] == 2
    assert summary["bands"]["moderate"]["count"] == 2
    assert summary["bands"]["high"]["count"] == 2
    assert summary["bands"]["low"]["average_risk_score"] == 25.0
    assert summary["overall_average_risk_score"] == 52.2


def test_member_risk_summary_empty():
    conn = store.connect(":memory:")
    summary = analytics.member_risk_summary(conn)
    assert summary["total_members"] == 0
    assert summary["overall_average_risk_score"] is None
    assert summary["bands"]["high"]["average_risk_score"] is None


def _complete_task_on(conn, task_id, completed_at):
    store.transition_task(conn, task_id, "in_progress")
    store.transition_task(conn, task_id, "completed")
    conn.execute(
        "UPDATE care_tasks SET completed_at = ? WHERE id = ?",
        (completed_at, task_id),
    )
    conn.commit()


def test_throughput_series(conn):
    store.create_task(conn, "MBR-0001", {"task_type": "medication-review", "due_date": "2026-12-01"})
    store.create_task(conn, "MBR-0002", {"task_type": "care-plan-review", "due_date": "2026-12-02"})
    store.create_task(conn, "MBR-0003", {"task_type": "care-plan-review", "due_date": "2026-12-03"})
    _complete_task_on(conn, "TSK-0001", "2026-12-01T10:00:00Z")
    _complete_task_on(conn, "TSK-0002", "2026-12-02T11:00:00Z")
    result = analytics.throughput(conn, days=3, as_of="2026-12-02")
    assert result["total_completed"] == 2
    assert result["daily_average"] == 0.67
    assert result["series"] == [
        {"day": "2026-11-30", "completed": 0},
        {"day": "2026-12-01", "completed": 1},
        {"day": "2026-12-02", "completed": 1},
    ]
    with pytest.raises(ValueError, match="days must be"):
        analytics.throughput(conn, days=0)


def test_overdue_tasks(conn):
    store.create_task(conn, "MBR-0001", {"task_type": "medication-review", "due_date": "2026-11-20"})
    store.create_task(conn, "MBR-0002", {"task_type": "care-plan-review", "due_date": "2026-12-20"})
    store.create_task(conn, "MBR-0003", {"task_type": "referral-follow-up", "due_date": "2026-11-25"})
    _complete_task_on(conn, "TSK-0003", "2026-11-26T09:00:00Z")
    result = analytics.overdue_tasks(conn, as_of="2026-12-01")
    assert result["count"] == 1
    assert result["tasks"][0]["id"] == "TSK-0001"
