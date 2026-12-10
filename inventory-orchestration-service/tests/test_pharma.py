"""Tests for the pharma distribution layer (FEFO, SQL, audit, recall)."""

from datetime import date

import pytest

from inventory_orchestration.pharma import PharmaDistributor, PharmaError

TODAY = date(2026, 12, 10)


@pytest.fixture()
def dist():
    d = PharmaDistributor(today=TODAY)
    d.receive_lot("LOT-LATE", "SKU-1", 100, "2027-06-01")
    d.receive_lot("LOT-EARLY", "SKU-1", 40, "2027-01-15")
    d.receive_lot("LOT-EXPIRED", "SKU-1", 500, "2026-01-01")
    d.receive_lot("LOT-QUAR", "SKU-1", 500, "2027-02-01", quarantined=True)
    return d


def test_fefo_draws_earliest_expiry_first(dist):
    alloc = dist.allocate_order("ORD-1", "SKU-1", 60)
    assert alloc == [
        {"lot_id": "LOT-EARLY", "qty": 40, "expiry": "2027-01-15"},
        {"lot_id": "LOT-LATE", "qty": 20, "expiry": "2027-06-01"},
    ]


def test_expired_and_quarantined_never_allocated(dist):
    alloc = dist.allocate_order("ORD-2", "SKU-1", 10_000)
    assert {a["lot_id"] for a in alloc} == {"LOT-EARLY", "LOT-LATE"}
    assert sum(a["qty"] for a in alloc) == 140  # partial, not padded


def test_allocation_is_idempotent_per_order(dist):
    first = dist.allocate_order("ORD-3", "SKU-1", 30)
    again = dist.allocate_order("ORD-3", "SKU-1", 30)
    assert first == again
    assert dist.on_hand("SKU-1") == 110  # reserved once, not twice


def test_cold_chain_requires_refrigerated_order():
    d = PharmaDistributor(today=TODAY)
    d.receive_lot("LOT-COLD", "SKU-VAX", 50, "2027-03-01", cold_chain=True)
    with pytest.raises(PharmaError):
        d.allocate_order("ORD-4", "SKU-VAX", 10, refrigerated=False)
    alloc = d.allocate_order("ORD-4", "SKU-VAX", 10, refrigerated=True)
    assert alloc[0]["qty"] == 10


def test_expiry_risk_report(dist):
    risk = dist.expiry_risk(within_days=90)
    assert [r["lot_id"] for r in risk] == ["LOT-EARLY"]


def test_recall_trace_lists_receiving_orders(dist):
    dist.allocate_order("ORD-5", "SKU-1", 50)
    dist.allocate_order("ORD-6", "SKU-1", 10)
    trace = dist.recall_trace("LOT-LATE")
    assert [(t["order_id"], t["qty"]) for t in trace] == [
        ("ORD-5", 10), ("ORD-6", 10)]


def test_unknown_sku_and_bad_qty_rejected(dist):
    with pytest.raises(PharmaError):
        dist.allocate_order("ORD-7", "NOPE", 1)
    with pytest.raises(PharmaError):
        dist.allocate_order("ORD-8", "SKU-1", 0)
    with pytest.raises(PharmaError):
        dist.receive_lot("LOT-X", "SKU-1", 0, "2027-01-01")
