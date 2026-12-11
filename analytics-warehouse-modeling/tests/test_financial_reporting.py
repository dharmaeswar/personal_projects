"""Tests for src/financial_reporting.py (Pipe Data Engineer update)."""
import sqlite3
from datetime import date

import pytest

from src.financial_reporting import (
    amortization_schedule,
    audit_advances,
    build_loan_tape,
    delinquency_bucket,
    load_financial_warehouse,
    mart_portfolio,
    portfolio_summary,
    reconcile_to_source,
    revenue_recognition_schedule,
)

AS_OF = date(2026, 12, 11)
ADVANCES = [
    {"advance_id": "A1", "merchant_id": "M1",
     "funded_date": date(2026, 10, 1), "due_date": date(2027, 1, 1),
     "amount": 10000.00},
    {"advance_id": "A2", "merchant_id": "M1",
     "funded_date": date(2026, 8, 1), "due_date": date(2026, 11, 1),
     "amount": 5000.00},
    {"advance_id": "A3", "merchant_id": "M2",
     "funded_date": date(2026, 5, 1), "due_date": date(2026, 8, 1),
     "amount": 8000.00},
    {"advance_id": "A4", "merchant_id": "M2",
     "funded_date": date(2026, 9, 1), "due_date": date(2026, 12, 1),
     "amount": 3000.00},
]
REPAYMENTS = [
    {"repayment_id": "R1", "advance_id": "A1",
     "paid_date": date(2026, 11, 1), "amount": 2500.00},
    {"repayment_id": "R2", "advance_id": "A2",
     "paid_date": date(2026, 10, 15), "amount": 5000.00},
    {"repayment_id": "R3", "advance_id": "A3",
     "paid_date": date(2026, 7, 1), "amount": 1000.00},
    # After AS_OF: must not count in the Dec 11 tape.
    {"repayment_id": "R4", "advance_id": "A4",
     "paid_date": date(2026, 12, 20), "amount": 3000.00},
]


def test_amortization_pays_off_exactly():
    rows = amortization_schedule(12000.00, 0.12, 12)
    assert rows[-1]["balance"] == 0.00
    assert round(sum(r["principal"] for r in rows), 2) == 12000.00
    assert all(r["payment"] == rows[0]["payment"] for r in rows[:-1])


def test_amortization_zero_rate():
    rows = amortization_schedule(1000.00, 0.0, 3)
    assert [r["interest"] for r in rows] == [0.0, 0.0, 0.0]
    assert round(sum(r["payment"] for r in rows), 2) == 1000.00
    assert rows[-1]["balance"] == 0.00


def test_amortization_rejects_bad_inputs():
    with pytest.raises(ValueError):
        amortization_schedule(0, 0.1, 12)
    with pytest.raises(ValueError):
        amortization_schedule(1000, -0.1, 12)
    with pytest.raises(ValueError):
        amortization_schedule(1000, 0.1, 0)


def test_revenue_recognition_sums_to_fee():
    rows = revenue_recognition_schedule(1000.00, 3)
    assert round(sum(r["recognized"] for r in rows), 2) == 1000.00
    assert rows[-1]["deferred"] == 0.00
    assert rows[0]["recognized"] == 333.33


def test_delinquency_buckets():
    assert delinquency_bucket(0) == "current"
    assert delinquency_bucket(30) == "1-30"
    assert delinquency_bucket(31) == "31-60"
    assert delinquency_bucket(90) == "61-90"
    assert delinquency_bucket(91) == "90+"


def test_loan_tape_balances_and_buckets():
    tape = {r["advance_id"]: r
            for r in build_loan_tape(ADVANCES, REPAYMENTS, AS_OF)}
    assert tape["A1"]["outstanding_balance"] == 7500.00
    assert tape["A1"]["delinquency_bucket"] == "current"
    assert tape["A2"]["outstanding_balance"] == 0.00  # fully repaid
    assert tape["A2"]["delinquency_bucket"] == "current"
    assert tape["A3"]["outstanding_balance"] == 7000.00
    assert tape["A3"]["delinquency_bucket"] == "90+"
    assert tape["A3"]["charge_off"] is True
    # Repayment after as_of is excluded: A4 still owes the full amount.
    assert tape["A4"]["outstanding_balance"] == 3000.00
    assert tape["A4"]["delinquency_bucket"] == "1-30"


def test_loan_tape_historical_as_of():
    tape = {r["advance_id"]: r for r in build_loan_tape(
        ADVANCES, REPAYMENTS, date(2026, 10, 31))}
    assert tape["A1"]["outstanding_balance"] == 10000.00  # R1 not yet paid
    assert tape["A3"]["days_past_due"] == 91
    assert tape["A3"]["delinquency_bucket"] == "90+"


def test_portfolio_summary():
    summary = portfolio_summary(build_loan_tape(ADVANCES, REPAYMENTS, AS_OF))
    assert summary["advance_count"] == 4
    assert summary["total_outstanding"] == 17500.00
    assert summary["charge_off_balance"] == 7000.00
    assert summary["balance_by_bucket"]["90+"] == 7000.00


def test_reconcile_clean_and_mismatch():
    tape = build_loan_tape(ADVANCES, REPAYMENTS, AS_OF)
    source = {r["advance_id"]: r["outstanding_balance"] for r in tape}
    assert reconcile_to_source(tape, source)["reconciled"] is True
    source["A1"] = 7499.99
    del source["A4"]
    source["A9"] = 10.00
    result = reconcile_to_source(tape, source)
    assert result["reconciled"] is False
    reasons = {m["advance_id"]: m["reason"] for m in result["mismatches"]}
    assert reasons == {"A1": "balance_mismatch", "A4": "missing_in_source",
                       "A9": "missing_in_tape"}


def test_audit_flags_bad_rows():
    advances = ADVANCES + [
        {"advance_id": "A1", "merchant_id": "M1",
         "funded_date": date(2026, 10, 1), "due_date": date(2027, 1, 1),
         "amount": 100.00},
        {"advance_id": "A5", "merchant_id": "M2",
         "funded_date": date(2026, 10, 1), "due_date": date(2026, 9, 1),
         "amount": -50.00},
    ]
    repayments = REPAYMENTS + [
        {"repayment_id": "R9", "advance_id": "ZZ",
         "paid_date": date(2026, 11, 1), "amount": 10.00},
        {"repayment_id": "R10", "advance_id": "A2",
         "paid_date": date(2026, 11, 2), "amount": 1.00},
    ]
    checks = {(f["advance_id"], f["check"])
              for f in audit_advances(advances, repayments)}
    assert ("A1", "duplicate_advance") in checks
    assert ("A5", "non_positive_amount") in checks
    assert ("A5", "due_before_funded") in checks
    assert ("ZZ", "orphan_repayment") in checks
    assert ("A2", "over_repaid") in checks


def test_audit_clean_feed():
    assert audit_advances(ADVANCES, REPAYMENTS) == []


def test_sql_mart_matches_python_tape():
    conn = sqlite3.connect(":memory:")
    merchants = [{"merchant_id": "M1", "merchant_name": "Alpha",
                  "segment": "retail"},
                 {"merchant_id": "M2", "merchant_name": "Beta",
                  "segment": "saas"}]
    load_financial_warehouse(conn, merchants, ADVANCES, REPAYMENTS)
    mart = {r["delinquency_bucket"]: r for r in mart_portfolio(conn, AS_OF)}
    summary = portfolio_summary(build_loan_tape(ADVANCES, REPAYMENTS, AS_OF))
    for bucket, balance in summary["balance_by_bucket"].items():
        assert mart[bucket]["outstanding_balance"] == balance
    assert sum(r["advance_count"] for r in mart.values()) == 4
