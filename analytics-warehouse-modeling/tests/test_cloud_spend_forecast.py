"""Tests for src/cloud_spend_forecast.py (Parallel Analytics Engineer update)."""
import pytest

from src.cloud_spend_forecast import (
    BOOKING_FIELDS, SPEND_FIELDS, bookings_metrics, commitment_analysis,
    forecast_report, monthly_totals, scenario_forecast, spend_by_service,
    trend_forecast, validate_rows,
)

SPEND = [
    {"month": "2026-09", "service": "compute", "cost_cents": 100_00},
    {"month": "2026-09", "service": "storage", "cost_cents": 50_00},
    {"month": "2026-10", "service": "compute", "cost_cents": 120_00},
    {"month": "2026-10", "service": "storage", "cost_cents": 50_00},
    {"month": "2026-11", "service": "compute", "cost_cents": 140_00},
    {"month": "2026-11", "service": "storage", "cost_cents": 50_00},
]
BOOKINGS = [
    {"month": "2026-10", "account": "A1", "bookings_cents": 1000_00,
     "billings_cents": 800_00, "revenue_cents": 600_00},
    {"month": "2026-11", "account": "A1", "bookings_cents": 500_00,
     "billings_cents": 500_00, "revenue_cents": 700_00},
    {"month": "2026-11", "account": "A2", "bookings_cents": 300_00,
     "billings_cents": 300_00, "revenue_cents": 100_00},
]


def test_validate_quarantines_bad_rows_with_reasons():
    rows = SPEND + [
        {"month": "2026-13", "service": "compute", "cost_cents": 1},
        {"month": "2026-11", "service": "compute", "cost_cents": -5},
        {"month": "2026-11", "cost_cents": 5},
    ]
    clean, bad = validate_rows(rows, SPEND_FIELDS)
    assert len(clean) == len(SPEND)
    assert len(bad) == 3
    assert all(reason for _, reason in bad)


def test_monthly_totals_sorted_and_summed():
    assert monthly_totals(SPEND, "cost_cents") == [
        ("2026-09", 150_00), ("2026-10", 170_00), ("2026-11", 190_00)]


def test_spend_by_service_shares_sum_to_100():
    out = spend_by_service(SPEND)
    assert out[0]["service"] == "compute"
    assert out[0]["cost_cents"] == 360_00
    assert abs(sum(r["share_pct"] for r in out) - 100.0) < 0.05


def test_trend_forecast_linear_series_exact():
    series = monthly_totals(SPEND, "cost_cents")  # +20_00/month, exact
    fc = trend_forecast(series, 3)
    assert [f["forecast_cents"] for f in fc] == [210_00, 230_00, 250_00]
    assert all(f["low_cents"] == f["forecast_cents"] == f["high_cents"]
               for f in fc)  # zero residuals -> zero-width band
    assert fc[0]["slope_cents_per_month"] == 20_00


def test_trend_forecast_band_widens_with_noise():
    series = [("2026-08", 100_00), ("2026-09", 200_00),
              ("2026-10", 120_00), ("2026-11", 220_00)]
    fc = trend_forecast(series, 2)
    assert all(f["low_cents"] < f["forecast_cents"] < f["high_cents"]
               for f in fc)


def test_trend_forecast_needs_two_points():
    with pytest.raises(ValueError):
        trend_forecast([("2026-11", 100_00)], 3)
    with pytest.raises(ValueError):
        trend_forecast(monthly_totals(SPEND, "cost_cents"), 0)


def test_scenario_forecast_compounds_growth():
    fc = scenario_forecast(100_00, 10.0, 2)
    assert [f["forecast_cents"] for f in fc] == [110_00, 121_00]


def test_commitment_waste_and_overflow():
    # Committed 100, used 80 at 30% discount: 20 wasted, savings on 80.
    a = commitment_analysis(100_00, 80_00, 30.0)
    assert a["covered_cents"] == 80_00
    assert a["waste_cents"] == 20_00
    assert a["overflow_cents"] == 0
    assert a["savings_cents"] == 24_00
    assert a["coverage_pct"] == 100.0
    # Used above commitment: overflow billed on demand.
    b = commitment_analysis(100_00, 130_00, 30.0)
    assert b["overflow_cents"] == 30_00
    assert b["waste_cents"] == 0
    assert b["coverage_pct"] == pytest.approx(76.92)


def test_commitment_rejects_bad_inputs():
    with pytest.raises(ValueError):
        commitment_analysis(-1, 0, 10.0)
    with pytest.raises(ValueError):
        commitment_analysis(100, 100, 101.0)


def test_bookings_metrics_totals_and_deferred():
    m = bookings_metrics(BOOKINGS)
    assert m["bookings_cents"] == 1800_00
    assert m["billings_cents"] == 1600_00
    assert m["revenue_cents"] == 1400_00
    assert m["deferred_cents"] == 200_00
    assert m["collection_ratio"] == pytest.approx(1600 / 1800, abs=1e-4)
    assert [r["month"] for r in m["monthly"]] == ["2026-10", "2026-11"]
    assert m["monthly"][1]["bookings_cents"] == 800_00


def test_forecast_report_end_to_end_excludes_quarantined():
    spend = SPEND + [{"month": "bad", "service": "compute",
                      "cost_cents": 999_00}]
    report = forecast_report(spend, BOOKINGS, horizon=2)
    assert report["spend_months"][-1] == ("2026-11", 190_00)
    assert report["spend_forecast"][0]["forecast_cents"] == 210_00
    assert report["bookings"]["revenue_cents"] == 1400_00
    assert len(report["quarantined"]) == 1
    assert "bad month" in report["quarantined"][0]["reason"]


def test_forecast_accuracy_mape_bias_and_unscored():
    from src.cloud_spend_forecast import forecast_accuracy
    out = forecast_accuracy(
        {"2026-10": 110_00, "2026-11": 190_00, "2026-12": 210_00},
        {"2026-10": 100_00, "2026-11": 190_00, "2026-09": 150_00})
    assert [r["month"] for r in out["monthly"]] == ["2026-10", "2026-11"]
    assert out["monthly"][0]["variance_cents"] == -10_00
    assert out["monthly"][0]["variance_pct"] == pytest.approx(-9.09)
    assert out["mape_pct"] == pytest.approx(5.0)  # (10% + 0%) / 2
    assert out["bias_pct"] == pytest.approx(100 * 10_00 / 290_00, abs=0.01)
    assert out["unscored_forecast_months"] == ["2026-12"]
    assert out["unscored_actual_months"] == ["2026-09"]


def test_forecast_accuracy_needs_overlap():
    from src.cloud_spend_forecast import forecast_accuracy
    with pytest.raises(ValueError):
        forecast_accuracy({"2026-12": 1}, {"2026-11": 1})


def test_finance_dashboard_joins_spend_and_bookings():
    from src.cloud_spend_forecast import finance_dashboard
    out = finance_dashboard(SPEND, BOOKINGS)
    rows = {r["month"]: r for r in out["monthly"]}
    assert sorted(rows) == ["2026-09", "2026-10", "2026-11"]
    assert rows["2026-09"]["spend_cents"] == 150_00
    assert rows["2026-09"]["revenue_cents"] == 0
    assert rows["2026-09"]["spend_share_of_revenue_pct"] is None
    assert rows["2026-11"]["spend_cents"] == 190_00
    assert rows["2026-11"]["bookings_cents"] == 800_00
    assert rows["2026-11"]["spend_share_of_revenue_pct"] == pytest.approx(
        100 * 190_00 / 800_00)
    assert out["quarantined_count"] == 0


def test_finance_dashboard_counts_quarantined():
    from src.cloud_spend_forecast import finance_dashboard
    bad = SPEND + [{"month": "bad", "service": "compute", "cost_cents": 5}]
    out = finance_dashboard(bad, BOOKINGS)
    assert out["quarantined_count"] == 1
    assert sum(r["spend_cents"] for r in out["monthly"]) == 510_00
