from client_analytics.portfolio_reporting import (
    validate, monthly_report, adhoc, forecast_next, refine_forecast,
    flags, executive_narrative, METRICS)

def row(month, portfolio="A", volume=100, cost=5000, quality=0.95, fc=105, cap=120):
    return {"month": month, "portfolio": portfolio, "volume": volume, "cost": cost,
            "quality_rate": quality, "forecast_volume": fc, "capacity": cap}

ROWS = [row("2026-10", volume=100, fc=110), row("2026-10", "B", 50, 3000, 0.90, 48, 60),
        row("2026-11", volume=120, fc=115), row("2026-11", "B", 60, 3300, 0.92, 62, 60),
        row("2026-12", volume=140, fc=150, cap=130), row("2026-12", "B", 70, 3600, 0.94, 68, 60)]

def test_validate_clean(): assert validate(ROWS) == []
def test_validate_defects():
    bad = validate(ROWS + [row("2026-12"), row("2027-01", volume=-1, quality=1.5, cap=0)])
    kinds = {k for _, k in bad}
    assert {"duplicate", "negative_volume", "bad_quality_rate", "bad_capacity"} <= kinds
def test_monthly_metrics():
    r = monthly_report(ROWS)
    assert [x["month"] for x in r] == ["2026-10", "2026-11", "2026-12"]
    assert r[0]["volume"] == 150 and r[0]["cost_per_item"] == round(8000/150, 2)
def test_forecast_error_and_utilization():
    r = monthly_report(ROWS)[-1]
    assert r["forecast_error_pct"] == round((218-210)/210*100, 2)
    assert r["utilization"] > 1
def test_adhoc_slice():
    assert monthly_report(ROWS)[0]["volume"] != adhoc(ROWS, "A")[0]["volume"] == 100
def test_forecast_next_capacity_cost():
    p = forecast_next(monthly_report(ROWS), growth=0.05)
    assert p["projected_volume"] > 210
    assert p["required_capacity_at_90pct"] > p["projected_volume"]
    assert p["projected_cost"] > 0 and p["trend_per_month"] == 30.0
def test_refine_bias():
    assert refine_forecast(monthly_report(ROWS))["mape_pct"] > 0
    biased = [{"forecast_error_pct": 12.0}, {"forecast_error_pct": 10.0}]
    assert refine_forecast(biased)["recommendation"] == "reduce forecast by bias"
def test_flags_risks_opportunities():
    names = {n for n, _ in flags(monthly_report(ROWS))}
    assert "growth_opportunity" in names and "capacity_risk" in names
def test_narrative_actionable():
    r = monthly_report(ROWS); s = executive_narrative(r, forecast_next(r))
    assert "projected" in s and "capacity" in s and "budget" in s
def test_metrics_defined(): assert len(METRICS) == 5 and all(METRICS.values())
