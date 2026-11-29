import pandas as pd

from demand_forecast import data
from demand_forecast.backtest import backtest
from demand_forecast.integrate import integrate
from demand_forecast.prescribe import prescribe
from demand_forecast.report import build_report
from run_demo import forecast_next_days


def _frame():
    frame, _ = integrate(data.generate_network())
    return frame


def test_backtest_returns_all_four_models_sorted():
    results = backtest(_frame())
    assert set(results["model"]) == {
        "seasonal_naive", "ridge", "gradient_boosting", "ensemble"}
    assert results["mape"].is_monotonic_increasing
    assert (results["mape"] > 0).all()
    # Fold 2 covers the December peak season, where every model is
    # worse; 20% bounds the honest peak-season error.
    assert (results["mape"] < 20).all()


def test_ensemble_is_best_or_near_best():
    results = backtest(_frame())
    ens = results[results["model"] == "ensemble"]["mape"].iloc[0]
    best = results["mape"].min()
    assert ens <= best + 1.0


def test_forecast_next_days_shape_and_values():
    frame = _frame()
    results = backtest(frame)
    weights = {r["model"]: 1.0 for _, r in results.iterrows()}
    total = sum(weights.values())
    weights = {k: v / total for k, v in weights.items()}
    forecast = forecast_next_days(frame, weights, days=14)
    assert len(forecast) == 3 * 14
    assert set(forecast["hub"]) == {"MEM", "DAL", "PIT"}
    assert (forecast["forecast_shipments"] > 0).all()
    assert forecast["date"].min() > frame["date"].max()


def test_prescribe_flags_shortfall_and_report_mentions_it():
    frame = _frame()
    results = backtest(frame)
    forecast = forecast_next_days(
        frame, {"seasonal_naive": 0.2, "ridge": 0.4, "gradient_boosting": 0.4})
    plan = prescribe(forecast, staffed_hours={"MEM": 1.0, "DAL": 1.0, "PIT": 1.0})
    assert (plan["action"] == "ADD STAFF").all()
    assert (plan["shortfall_hours"] > 0).all()
    report = build_report(frame, results, forecast, plan)
    assert "Best model" in report
    assert "ADD STAFF" not in report  # report counts, it does not list actions
    assert "need extra staffing" in report


def test_prescribe_ok_when_hours_cover_forecast():
    frame = _frame()
    results = backtest(frame)
    forecast = forecast_next_days(
        frame, {"seasonal_naive": 0.2, "ridge": 0.4, "gradient_boosting": 0.4})
    plan = prescribe(forecast, staffed_hours={"MEM": 99.0, "DAL": 99.0, "PIT": 99.0})
    assert (plan["action"] == "OK").all()
