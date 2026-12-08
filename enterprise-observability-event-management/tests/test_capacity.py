"""Tests for capacity planning (observability/capacity.py)."""
import pytest

from observability.capacity import capacity_from_cpu_events, forecast_capacity
from observability.events import generate_events


def test_rising_trend_forecasts_saturation():
    # 67% now, rising 1 point/day, threshold 85% -> 18 days out.
    fc = forecast_capacity("cpu_pct", "payments-api",
                           [60.0, 61.0, 62.0, 63.0, 64.0, 65.0, 66.0, 67.0])
    assert fc.days_to_saturation == pytest.approx(18.0, abs=1.0)
    assert fc.current_pct == 67.0
    assert fc.headroom_pct == pytest.approx(18.0)
    assert "45 days" in fc.recommendation


def test_urgent_forecast_when_inside_two_weeks():
    fc = forecast_capacity("cpu_pct", "auth-service",
                           [70.0, 72.0, 74.0, 76.0, 78.0, 80.0])
    assert fc.days_to_saturation is not None and fc.days_to_saturation <= 14
    assert "within" in fc.recommendation


def test_flat_trend_never_saturates():
    fc = forecast_capacity("cpu_pct", "gateway", [40.0] * 10)
    assert fc.days_to_saturation is None
    assert fc.trend_pct_per_day == 0.0
    assert "No scaling needed" in fc.recommendation


def test_falling_trend_never_saturates():
    fc = forecast_capacity("cpu_pct", "gateway", [70.0, 68.0, 66.0, 64.0])
    assert fc.days_to_saturation is None


def test_already_saturated_reports_zero_days():
    fc = forecast_capacity("cpu_pct", "inventory-db", [80.0, 84.0, 86.0])
    assert fc.days_to_saturation == 0.0
    assert "Scale now" in fc.recommendation


def test_empty_series_rejected():
    with pytest.raises(ValueError):
        forecast_capacity("cpu_pct", "gateway", [])


def test_capacity_from_synthetic_cpu_events():
    events = generate_events(seed=42)
    fc = capacity_from_cpu_events(events, "auth-service")
    assert fc.service == "auth-service"
    assert 0.0 <= fc.current_pct <= 100.0
    # One 4-hour window is a single day of data: no trend can be proven.
    assert fc.days_to_saturation is None


def test_capacity_from_cpu_events_unknown_service():
    events = generate_events(seed=42)
    with pytest.raises(ValueError):
        capacity_from_cpu_events(events, "no-such-service")
