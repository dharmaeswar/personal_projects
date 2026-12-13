from datetime import date, timedelta

from master_data.costing import escalation_queue, margin_summary, validate_cost_records

AS_OF = date(2026, 12, 12)


def rec(sku="SKU-1", cost=80.0, price=100.0, days=10, currency="USD"):
    return {"sku": sku, "unit_cost": cost, "list_price": price,
            "cost_updated": AS_OF - timedelta(days=days), "currency": currency}


def test_clean_record_passes():
    clean, exc = validate_cost_records([rec()], AS_OF)
    assert len(clean) == 1 and exc == []


def test_duplicate_sku_flagged():
    _, exc = validate_cost_records([rec(), rec()], AS_OF)
    assert [e["issue"] for e in exc] == ["duplicate_sku"]


def test_missing_and_nonpositive_cost():
    _, exc = validate_cost_records([rec(cost=None), rec("SKU-2", cost=0)], AS_OF)
    assert {e["issue"] for e in exc} == {"missing_cost", "nonpositive_cost"}


def test_negative_margin_flagged():
    _, exc = validate_cost_records([rec(cost=120.0)], AS_OF)
    assert exc[0]["issue"] == "negative_margin"


def test_stale_cost_flagged():
    _, exc = validate_cost_records([rec(days=200)], AS_OF)
    assert exc[0]["issue"] == "stale_cost"


def test_currency_mismatch_and_blank_sku():
    _, exc = validate_cost_records([rec(sku="", currency="EUR")], AS_OF)
    assert {e["issue"] for e in exc} == {"missing_sku", "currency_mismatch"}


def test_margin_summary_and_queue():
    clean, exc = validate_cost_records(
        [rec(), rec("SKU-2", cost=50.0), rec("SKU-3", cost=None)], AS_OF)
    assert margin_summary(clean) == {"records": 2, "avg_margin_pct": 35.0}
    assert escalation_queue(exc) == {"missing_cost": ["SKU-3"]}
