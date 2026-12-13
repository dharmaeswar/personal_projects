from client_analytics.fpa import (seed_financials, variance_report,
                                  profitability, forecast, ratios, to_csv,
                                  management_summary, LINES)

ROWS = seed_financials()


def test_seed_shape_and_determinism():
    assert len(ROWS) == 60 and seed_financials() == ROWS
    assert {r["line"] for r in ROWS} == set(LINES)


def test_variance_math_and_flags():
    rows = [dict(month="2026-01", line="Deposits", budget_rev=1000.0,
                 actual_rev=900.0, budget_exp=600.0, actual_exp=660.0)]
    var = variance_report(rows)
    rev, exp = var[0], var[1]
    assert rev["variance_pct"] == -10.0 and rev["flag"] == "FOLLOW_UP"
    assert exp["variance_pct"] == 10.0 and exp["flag"] == "FOLLOW_UP"


def test_variance_within_threshold_ok():
    rows = [dict(month="2026-01", line="Deposits", budget_rev=1000.0,
                 actual_rev=1020.0, budget_exp=600.0, actual_exp=590.0)]
    assert all(v["flag"] == "OK" for v in variance_report(rows))


def test_profitability_concentration_sums_100():
    prof = profitability(ROWS)
    assert abs(sum(p["concentration_pct"] for p in prof) - 100.0) < 0.1
    assert all(p["profit"] == round(p["revenue"] - p["expense"], 2) for p in prof)


def test_forecast_horizon_and_trend():
    fc = forecast(ROWS, horizon=3)
    assert len(fc) == 3 and fc[0]["period"] == 13


def test_ratios_consistent():
    r = ratios(ROWS)
    assert abs(r["efficiency_ratio_pct"] + r["net_margin_pct"] - 100.0) < 0.1


def test_csv_export_header():
    text = to_csv(profitability(ROWS))
    assert text.splitlines()[0].startswith("line,revenue,expense")
    assert len(text.splitlines()) == 6


def test_management_summary():
    s = management_summary(ROWS)
    assert s["best_margin_line"] in LINES and len(s["forecast"]) == 3
