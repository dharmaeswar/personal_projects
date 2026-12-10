import pytest

from rhel_ops.capacity import (
    capacity_alert,
    days_to_threshold,
    fleet_capacity_report,
    trend_per_day,
)


def test_trend_positive_slope():
    assert trend_per_day([50.0, 52.0, 54.0, 56.0]) == pytest.approx(2.0)


def test_days_to_threshold_linear():
    # last sample 56, +2/day, threshold 85 -> 14.5 days
    assert days_to_threshold([50.0, 52.0, 54.0, 56.0], 85.0) == pytest.approx(14.5)


def test_already_over_threshold_is_zero():
    assert days_to_threshold([80.0, 90.0], 85.0) == 0.0


def test_falling_trend_never_reaches():
    assert days_to_threshold([70.0, 65.0, 60.0], 85.0) is None


def test_flat_trend_never_reaches():
    assert days_to_threshold([50.0, 50.0, 50.0], 85.0) is None


def test_alert_severities():
    assert capacity_alert("h1", "disk", [80.0, 84.0]).severity == "critical"
    assert capacity_alert("h1", "disk", [50.0, 52.0, 54.0, 56.0]).severity == "warning"
    assert capacity_alert("h1", "disk", [60.0, 59.0, 58.0]).severity == "ok"


def test_fleet_report_orders_soonest_first():
    report = fleet_capacity_report({
        ("web-1", "disk"): [60.0, 59.0, 58.0],
        ("web-2", "disk"): [80.0, 84.0],
        ("db-1", "memory"): [50.0, 52.0, 54.0, 56.0],
    })
    assert [a.host for a in report] == ["web-2", "db-1", "web-1"]


def test_invalid_samples_raise():
    with pytest.raises(ValueError):
        trend_per_day([50.0])
    with pytest.raises(ValueError):
        days_to_threshold([50.0, 120.0])
    with pytest.raises(ValueError):
        days_to_threshold([50.0, 60.0], 0.0)
