"""Tests for the supply-demand balance and pricing experiment module."""

import math

import pytest

from marketintel.marketplace_balance import (
    ExperimentArm,
    ZoneDayRow,
    analyze_price_experiment,
    balance_report,
    compute_balance,
    price_recommendation,
    required_sample_per_arm,
    seed_price_experiment,
    seed_zone_days,
)


def test_seed_has_14_days_x_5_zones():
    rows = seed_zone_days()
    assert len(rows) == 70
    assert sorted({r.zone for r in rows}) == [
        "Airport",
        "Downtown",
        "Suburbs",
        "University",
        "Waterfront",
    ]
    assert sorted({r.day for r in rows}) == list(range(1, 15))


def test_seed_is_deterministic():
    first = [(r.listed_cars, r.searches, r.bookings) for r in seed_zone_days()]
    second = [(r.listed_cars, r.searches, r.bookings) for r in seed_zone_days()]
    assert first == second


def test_seed_rows_are_sane():
    for row in seed_zone_days():
        assert row.listed_cars > 0
        assert row.searches > 0
        assert 0 <= row.bookings <= row.listed_cars
        assert row.avg_daily_price_usd > 0
        assert row.revenue_usd == pytest.approx(
            row.bookings * row.avg_daily_price_usd, abs=0.01
        )


def test_compute_balance_totals_match_rows():
    rows = seed_zone_days()
    balances = compute_balance(rows)
    assert len(balances) == 5
    assert sum(b.bookings for b in balances) == sum(r.bookings for r in rows)
    assert sum(b.searches for b in balances) == sum(r.searches for r in rows)
    assert sum(b.listed_car_days for b in balances) == sum(r.listed_cars for r in rows)


def test_compute_balance_rates_in_range():
    for b in compute_balance(seed_zone_days()):
        assert 0.0 <= b.utilization <= 1.0
        assert 0.0 <= b.booking_conversion <= 1.0
        assert b.searches_per_car > 0


def test_airport_is_underserved_and_suburbs_oversupplied():
    by_zone = {b.zone: b for b in compute_balance(seed_zone_days())}
    assert by_zone["Airport"].status == "underserved"
    assert by_zone["University"].status == "underserved"
    assert by_zone["Suburbs"].status == "oversupplied"
    assert by_zone["Downtown"].status == "balanced"
    assert by_zone["Waterfront"].status == "balanced"


def test_compute_balance_empty_input():
    assert compute_balance([]) == []


def test_price_recommendation_underserved_raises():
    by_zone = {b.zone: b for b in compute_balance(seed_zone_days())}
    rec = price_recommendation(by_zone["Airport"])
    assert rec["recommended_change_pct"] == 7.5
    assert rec["recommended_price_usd"] > rec["current_avg_price_usd"]
    assert "searches per listed car" in rec["reason"]


def test_price_recommendation_oversupplied_lowers():
    by_zone = {b.zone: b for b in compute_balance(seed_zone_days())}
    rec = price_recommendation(by_zone["Suburbs"])
    assert rec["recommended_change_pct"] == -7.5
    assert rec["recommended_price_usd"] < rec["current_avg_price_usd"]


def test_price_recommendation_balanced_holds():
    balanced = ZoneDayRow(
        zone="Test", day=1, listed_cars=100, searches=200,
        bookings=60, avg_daily_price_usd=50.0, revenue_usd=3000.0,
    )
    (zone_balance,) = compute_balance([balanced])
    assert zone_balance.status == "balanced"
    rec = price_recommendation(zone_balance)
    assert rec["recommended_change_pct"] == 0.0
    assert rec["recommended_price_usd"] == 50.0


def test_experiment_detects_positive_lift():
    control, treatment = seed_price_experiment()
    result = analyze_price_experiment(control, treatment)
    assert result["lift_pp"] > 0
    assert result["p_value"] < 0.05
    assert result["significant_at_0.05"] is True
    assert result["decision"].startswith("ship")
    assert result["srm_flag"] is False


def test_experiment_no_lift_does_not_ship():
    result = analyze_price_experiment(
        ExperimentArm("control", 5000, 1500),
        ExperimentArm("treatment", 5000, 1505),
    )
    assert result["significant_at_0.05"] is False
    assert result["decision"].startswith("do not ship")


def test_experiment_negative_lift_does_not_ship():
    result = analyze_price_experiment(
        ExperimentArm("control", 5000, 1750),
        ExperimentArm("treatment", 5000, 1500),
    )
    assert result["lift_pp"] < 0
    assert result["decision"].startswith("do not ship")


def test_experiment_srm_flag_blocks_ship():
    result = analyze_price_experiment(
        ExperimentArm("control", 9000, 3600),
        ExperimentArm("treatment", 1000, 450),
    )
    assert result["srm_flag"] is True
    assert "sample-ratio mismatch" in result["decision"]


def test_required_sample_grows_as_mde_shrinks():
    small_mde = required_sample_per_arm(0.30, 0.01)
    big_mde = required_sample_per_arm(0.30, 0.05)
    assert small_mde > big_mde > 0
    assert required_sample_per_arm(0.30, 0.02) == math.ceil(
        ((1.96 + 0.84) ** 2 * 2 * 0.31 * 0.69) / 0.02**2
    )


def test_balance_report_shape_and_summary():
    report = balance_report()
    assert report["window_days"] == 14
    assert report["zones"] == 5
    assert len(report["zone_balance"]) == 5
    assert len(report["price_recommendations"]) == 5
    assert report["total_bookings"] > 0
    assert report["total_revenue_usd"] > 0
    assert "Underserved zones" in report["exec_summary"]
    assert "Airport" in report["exec_summary"]
