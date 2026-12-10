"""Tests for the Liquidity & Financing derived-data / BI analytics layer."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from financing.liquidity_analytics import (  # noqa: E402
    DERIVED_SQL,
    Position,
    bi_extract,
    concentration_flags,
    demo_rows,
    extract_csv,
    ingest,
    reconcile,
    rollup,
    summarize,
)


def _positions():
    return ingest(demo_rows()).positions


def test_ingest_loads_good_rows_and_quarantines_bad():
    result = ingest(demo_rows())
    assert len(result.positions) == 4
    assert len(result.quarantine) == 1
    assert result.quarantine[0][1] == "negative balance"


def test_ingest_rejects_duplicate_and_unknown_desk():
    rows = demo_rows()[:1] * 2 + [
        {"position_id": "X-1", "desk": "fx", "counterparty": "CP",
         "asset_class": "equities", "balance": 1, "rate_bps": 1}]
    result = ingest(rows)
    reasons = [why for _, why in result.quarantine]
    assert "duplicate position_id" in reasons
    assert any("unknown desk" in r for r in reasons)


def test_ingest_rejects_balance_above_supply():
    rows = [{"position_id": "SL-9", "desk": "securities_lending",
             "counterparty": "CP", "asset_class": "equities",
             "balance": 200, "lendable_supply": 100, "rate_bps": 10}]
    assert ingest(rows).quarantine[0][1] == "balance exceeds lendable supply"


def test_utilization_and_hard_to_borrow():
    p = _positions()[0]  # SL-1: 40M of 50M supply
    assert p.utilization == 0.8
    assert p.hard_to_borrow is True


def test_annual_revenue_math():
    p = Position("P", "securities_lending", "CP", "equities",
                 balance=10_000_000, lendable_supply=20_000_000, rate_bps=50)
    assert p.annual_revenue == 50_000.0


def test_cash_drag_only_for_cash_desk():
    cash = [p for p in _positions() if p.desk == "cash_management"][0]
    assert cash.cash_drag == 30_000_000 * 25 / 10_000  # 435-410 bps
    lending = [p for p in _positions() if p.desk == "securities_lending"][0]
    assert lending.cash_drag == 0.0


def test_rollup_by_desk_totals():
    rows = rollup(_positions(), "desk")
    by_desk = {r["desk"]: r for r in rows}
    assert by_desk["securities_lending"]["balance"] == 52_000_000
    assert by_desk["securities_lending"]["hard_to_borrow"] == 1
    assert by_desk["cash_management"]["cash_drag"] == 75_000.0


def test_weighted_rate_bps():
    rows = rollup(_positions(), "counterparty")
    cp_a = [r for r in rows if r["counterparty"] == "CP-A"][0]
    expected = (40_000_000 * 85 + 25_000_000 * 22) / 65_000_000
    assert abs(cp_a["weighted_rate_bps"] - round(expected, 2)) < 0.01


def test_reconcile_true_and_false():
    positions = _positions()
    assert reconcile(positions, rollup(positions, "desk")) is True
    broken = rollup(positions, "desk")
    broken[0]["balance"] += 1000
    assert reconcile(positions, broken) is False


def test_concentration_flags():
    flags = concentration_flags(_positions())
    flagged = {(f["desk"], f["counterparty"]) for f in flags}
    # CP-A is 40M of 52M lending balance (>40%); CP-C is all of cash.
    assert ("securities_lending", "CP-A") in flagged
    assert ("cash_management", "CP-C") in flagged


def test_bi_extract_shape():
    rows = bi_extract(_positions())
    assert len(rows) == 4
    assert rows[0]["position_id"] == "SL-1"
    assert rows[0]["utilization"] == 0.8
    assert set(rows[0]) == {"position_id", "desk", "counterparty",
                            "asset_class", "balance", "utilization",
                            "rate_bps", "annual_revenue", "cash_drag",
                            "hard_to_borrow"}


def test_extract_csv_header_and_rows():
    text = extract_csv(_positions())
    lines = text.strip().splitlines()
    assert lines[0].startswith("position_id,desk,counterparty")
    assert len(lines) == 5


def test_derived_sql_covers_desks_and_metrics():
    assert "GROUP BY desk, counterparty" in DERIVED_SQL
    assert "cash_drag" in DERIVED_SQL
    assert "hard_to_borrow" in DERIVED_SQL


def test_summarize_end_to_end():
    summary = summarize()
    assert summary["loaded"] == 4
    assert summary["quarantined"] == [("BAD-1", "negative balance")]
    assert summary["reconciled"] is True
    assert summary["extract_rows"] == 4
