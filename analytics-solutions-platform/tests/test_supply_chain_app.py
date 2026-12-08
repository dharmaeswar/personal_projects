"""Tests for the supply-chain analytics application layer."""

import json

import pytest

from analytics_solutions.supply_chain_app import (
    DOMAINS,
    EnterpriseDataClient,
    WeeklyRecord,
    build_dashboard,
    chart_spec,
    compute_kpis,
    dashboard_json,
    exceptions,
    fill_rate,
    filter_bar,
    forecast_accuracy,
    inventory_turns,
    kpi_card,
    otif,
    seed_records,
)


def _record(**over):
    base = dict(sku="CHOC-BAR-100", plant="Dallas", domain="planning",
                week=1, forecast_units=1000, actual_units=1000,
                on_hand_units=1000, ordered_units=1000,
                shipped_units=950, on_time_units=900, lead_time_days=5)
    base.update(over)
    return WeeklyRecord(**base)


def test_seed_records_shape():
    recs = seed_records()
    assert len(recs) == 12 * 6
    assert all(r.sku for r in recs)
    assert set(r.domain for r in recs) <= set(DOMAINS)
    assert seed_records() == seed_records()  # deterministic seed


def test_forecast_accuracy_perfect():
    fa = forecast_accuracy([_record(), _record(week=2)])
    assert fa["accuracy"] == 1.0
    assert fa["wmape"] == 0.0
    assert fa["bias"] == 0.0


def test_forecast_accuracy_error():
    fa = forecast_accuracy([_record(forecast_units=1200, actual_units=1000)])
    assert fa["wmape"] == 0.2
    assert fa["accuracy"] == 0.8
    assert fa["bias"] == 0.2


def test_forecast_accuracy_empty():
    with pytest.raises(ValueError):
        forecast_accuracy([])


def test_fill_rate_and_otif():
    recs = [_record()]
    assert fill_rate(recs) == 0.95
    assert otif(recs) == 0.9


def test_fill_rate_zero_ordered():
    with pytest.raises(ValueError):
        fill_rate([_record(ordered_units=0)])


def test_inventory_turns():
    recs = [_record(shipped_units=100, on_hand_units=100, week=1)]
    # 100 shipped in 1 week -> 5200 annualised / 100 on hand = 52.0
    assert inventory_turns(recs) == 52.0


def test_compute_kpis_keys():
    kpis = compute_kpis(seed_records())
    for key in ("forecast_accuracy", "forecast_wmape", "forecast_bias",
                "fill_rate", "otif", "inventory_turns", "records", "weeks"):
        assert key in kpis
    assert 0 <= kpis["forecast_accuracy"] <= 1
    assert 0 <= kpis["fill_rate"] <= 1
    assert kpis["records"] == 72
    assert kpis["weeks"] == 12


def test_exceptions_flag_bad_week():
    bad = _record(forecast_units=2000, actual_units=1000,
                  shipped_units=800, lead_time_days=12)
    exc = exceptions([bad])
    assert len(exc) == 1
    assert len(exc[0]["reasons"]) == 3
    assert exc[0]["action"]  # every exception carries an action


def test_exceptions_clean_week_empty():
    assert exceptions([_record()]) == []


def test_kpi_card_requires_title():
    with pytest.raises(ValueError):
        kpi_card("", 1.0)
    card = kpi_card("Fill rate", 0.95)
    assert card["component"] == "kpi_card"
    assert card["value"] == 0.95


def test_filter_bar_dedupes_and_sorts():
    bar = filter_bar(["planning", "planning"], ["Dallas", "Dallas"], [2, 1])
    assert bar["domains"] == ["planning"]
    assert bar["weeks"] == [1, 2]


def test_chart_spec_rejects_bad_kind():
    with pytest.raises(ValueError):
        chart_spec("pie", "t", {})
    assert chart_spec("line", "t", {"a": [1]})["kind"] == "line"


def test_enterprise_client_paging():
    recs = seed_records()
    client = EnterpriseDataClient(recs)
    page1 = client.fetch_page(1, 25)
    assert len(page1["rows"]) == 25
    assert page1["total"] == 72
    assert page1["has_more"] is True
    page3 = client.fetch_page(3, 25)
    assert len(page3["rows"]) == 22
    assert page3["has_more"] is False
    assert len(client.fetch_all(page_size=25)) == 72


def test_enterprise_client_bad_page():
    client = EnterpriseDataClient(seed_records())
    with pytest.raises(ValueError):
        client.fetch_page(0, 25)
    with pytest.raises(ValueError):
        client.fetch_page(1, 0)
    with pytest.raises(ValueError):
        client.fetch_page(1, 101)


def test_build_dashboard_shape():
    dash = build_dashboard(seed_records())
    assert dash["title"] == "Supply Chain Analytics"
    assert len(dash["kpis"]) == 4
    assert dash["filters"]["component"] == "filter_bar"
    assert len(dash["charts"]) == 1
    assert isinstance(dash["exceptions"], list)
    assert dash["kpi_summary"]["records"] == 72


def test_build_dashboard_empty():
    with pytest.raises(ValueError):
        build_dashboard([])


def test_dashboard_json_round_trips():
    parsed = json.loads(dashboard_json(seed_records()))
    assert parsed["title"] == "Supply Chain Analytics"
    assert len(parsed["kpis"]) == 4
