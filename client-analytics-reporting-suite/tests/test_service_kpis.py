"""Tests for the service spares-supply-chain KPIs (service_kpis.py)."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from client_analytics import service_kpis


def _order(order_id, month, category, requested, fulfilled, promised, lead):
    return {"order_id": order_id, "month": month, "category": category,
            "part_id": "PRT-1", "requested_qty": requested,
            "fulfilled_qty": fulfilled, "promised_days": promised,
            "actual_lead_days": lead}


def test_generate_is_deterministic_and_counts():
    first = service_kpis.generate_orders()
    second = service_kpis.generate_orders()
    assert first == second
    assert len(first) == 240
    months = {o["month"] for o in first}
    assert months == set(service_kpis.MONTHS)


def test_validate_quarantines_all_three_planted_faults():
    orders = service_kpis.generate_orders()
    valid, exceptions = service_kpis.validate_orders(orders)
    assert len(valid) == 237
    assert len(exceptions) == 3
    checks = {e["order_id"]: e["check"] for e in exceptions}
    assert checks["ORD-0017"] == "fulfilled_exceeds_requested"
    assert checks["ORD-0042"] == "missing_lead_days"
    assert checks["ORD-0103"] == "bad_requested_qty"


def test_fill_rate_math_on_hand_built_orders():
    orders = [
        _order("O1", "2026-05", "Sensors", 10, 10, 5, 4),
        _order("O2", "2026-05", "Sensors", 10, 5, 5, 7),
        _order("O3", "2026-06", "Optics", 4, 4, 3, 3),
    ]
    by_cat = service_kpis.kpi_by_category(orders)
    sensors = [r for r in by_cat if r["category"] == "Sensors"][0]
    assert sensors["fill_rate_pct"] == 75.0
    assert sensors["backorder_rate_pct"] == 50.0
    assert sensors["on_time_pct"] == 50.0
    assert sensors["avg_lead_days"] == 5.5


def test_overall_kpis_and_trend():
    orders = [
        _order("O1", "2026-05", "Sensors", 10, 10, 5, 4),
        _order("O2", "2026-05", "Sensors", 10, 5, 5, 7),
        _order("O3", "2026-06", "Optics", 4, 4, 3, 3),
        _order("O4", "2026-08", "Optics", 8, 8, 3, 2),
        _order("O5", "2026-09", "Optics", 8, 8, 3, 2),
    ]
    overall = service_kpis.kpi_overall(orders)
    assert overall["orders"] == 5
    assert overall["fill_rate_pct"] == 87.5
    assert overall["on_time_pct"] == 80.0
    # First half (May-Jul): 19/24 = 79.17%; second half: 16/16 = 100%.
    assert overall["first_half_fill_pct"] == 79.17
    assert overall["second_half_fill_pct"] == 100.0
    assert overall["fill_trend_pp"] == 20.83


def test_empty_input_returns_zeros_and_insufficient_data():
    overall = service_kpis.kpi_overall([])
    assert overall["orders"] == 0
    assert overall["fill_rate_pct"] == 0.0
    assert service_kpis.kpi_by_category([]) == []
    summary = service_kpis.build_executive_summary(overall, [], [])
    assert "Insufficient data" in summary


def test_executive_summary_names_weakest_category_and_risks():
    orders = service_kpis.generate_orders()
    valid, exceptions = service_kpis.validate_orders(orders)
    overall = service_kpis.kpi_overall(valid)
    by_cat = service_kpis.kpi_by_category(valid)
    summary = service_kpis.build_executive_summary(overall, by_cat, exceptions)
    assert f"Fill rate {overall['fill_rate_pct']:.2f}%" in summary
    worst = min(by_cat, key=lambda r: r["fill_rate_pct"])
    assert worst["category"] in summary
    assert "quarantined" in summary
    assert "Opportunity" in summary


def test_write_outputs_creates_csv_and_summary(tmp_path):
    orders = service_kpis.generate_orders()
    valid, exceptions = service_kpis.validate_orders(orders)
    overall = service_kpis.kpi_overall(valid)
    by_cat = service_kpis.kpi_by_category(valid)
    summary = service_kpis.build_executive_summary(overall, by_cat, exceptions)
    written = service_kpis.write_outputs(str(tmp_path), by_cat, summary)
    assert written == ["service_kpis.csv", "service_executive_summary.txt"]
    csv_path = tmp_path / "service_kpis.csv"
    assert csv_path.exists()
    header = csv_path.read_text().splitlines()[0]
    assert header == ("category,orders,fill_rate_pct,backorder_rate_pct,"
                      "on_time_pct,avg_lead_days")
    rows = csv_path.read_text().splitlines()[1:]
    assert len(rows) == len(service_kpis.CATEGORIES)
    assert (tmp_path / "service_executive_summary.txt").read_text() == summary


def test_seeded_kpis_are_sane():
    orders = service_kpis.generate_orders()
    valid, _ = service_kpis.validate_orders(orders)
    overall = service_kpis.kpi_overall(valid)
    assert 80.0 < overall["fill_rate_pct"] < 100.0
    assert 0.0 < overall["backorder_rate_pct"] < 30.0
    assert 0.0 < overall["on_time_pct"] < 100.0
    assert 1.0 <= overall["avg_lead_days"] <= 20.0
