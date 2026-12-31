from demand_forecast.budget import *

def test_series_shapes_and_balance():
    d = synthetic_series(); assert len(d["revenue"]) == 72
    assert abs(d["balance"][-1] - (500 + sum(d["revenue"]) - sum(d["expense"]))) < 0.01
def test_forecast_horizon_and_phi():
    f = ar1_forecast(synthetic_series()["revenue"]); assert len(f["forecast"]) == 12 and -1 < f["phi"] < 1.5
def test_break_detected_near_planted():
    b = cusum_break(synthetic_series()["revenue"]); assert 36 <= b["break_index"] <= 60 and b["mean_after"] > b["mean_before"]
def test_scenarios_ordered_and_shock_lowers():
    y = synthetic_series()["revenue"]; s = monte_carlo_scenarios(y)
    assert s["p10"] < s["p50"] < s["p90"]
    assert monte_carlo_scenarios(y, shock=-5)["p50"] < s["p50"]
def test_conformal_band_contains_forecast():
    y = synthetic_series()["expense"]; c = conformal_interval(y); f = ar1_forecast(y)["forecast"]
    assert all(lo <= v <= hi for lo, v, hi in zip(c["lower"], f, c["upper"])) and c["calibration_n"] > 10
def test_report_keys():
    r = budget_report(); assert set(r) >= {"revenue", "expense", "balance_last"}
