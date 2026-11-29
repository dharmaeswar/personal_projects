import pytest

from cost_optimizer.forecast import forecast


def test_flat_series_forecasts_flat_run_rate():
    series = [("2026-11-%02d" % day, 100.0) for day in range(1, 15)]
    out = forecast(series, days_ahead=30)
    assert out["daily_forecast_usd"] == [100.0] * 30
    assert out["monthly_run_rate_usd"] == 3000.0
    assert out["trend_per_day_usd"] == 0.0


def test_rising_series_has_positive_trend_and_higher_run_rate():
    series = [("2026-11-%02d" % day, 100.0 + 10 * day) for day in range(1, 15)]
    out = forecast(series, days_ahead=30)
    assert out["trend_per_day_usd"] > 0
    assert out["monthly_run_rate_usd"] > 30 * 100


def test_forecast_needs_at_least_two_days():
    with pytest.raises(ValueError):
        forecast([("2026-11-01", 100.0)])
