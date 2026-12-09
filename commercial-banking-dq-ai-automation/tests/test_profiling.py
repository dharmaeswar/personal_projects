"""Tests for the seeded data and SQL profiling checks."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cb_dq_ai import data, profiling


def _conn():
    return data.build_db()


def test_row_counts_match_seed():
    conn = _conn()
    counts = data.row_counts(conn)
    assert counts == {"borrowers": 10, "loans": 15, "payments": 9}


def test_missing_risk_rating_found():
    conn = _conn()
    rows = profiling.run_check(conn, "DQ-01",
                               [s for c, _, s in profiling.CHECKS if c == "DQ-01"][0])
    assert [r["borrower_id"] for r in rows] == ["B1009"]


def test_duplicate_loan_id_found():
    conn = _conn()
    rows = profiling.run_check(conn, "DQ-03",
                               [s for c, _, s in profiling.CHECKS if c == "DQ-03"][0])
    assert len(rows) == 1 and rows[0]["loan_id"] == "L2001" and rows[0]["n"] == 2


def test_negative_outstanding_found():
    conn = _conn()
    rows = profiling.run_check(conn, "DQ-04",
                               [s for c, _, s in profiling.CHECKS if c == "DQ-04"][0])
    assert [r["loan_id"] for r in rows] == ["L2011"]


def test_outstanding_over_commitment_found():
    conn = _conn()
    rows = profiling.run_check(conn, "DQ-05",
                               [s for c, _, s in profiling.CHECKS if c == "DQ-05"][0])
    assert [r["loan_id"] for r in rows] == ["L2012"]


def test_maturity_before_origination_found():
    conn = _conn()
    rows = profiling.run_check(conn, "DQ-06",
                               [s for c, _, s in profiling.CHECKS if c == "DQ-06"][0])
    assert [r["loan_id"] for r in rows] == ["L2013"]


def test_unknown_borrower_found():
    conn = _conn()
    rows = profiling.run_check(conn, "DQ-07",
                               [s for c, _, s in profiling.CHECKS if c == "DQ-07"][0])
    assert [r["loan_id"] for r in rows] == ["L2014"]


def test_orphan_payment_found():
    conn = _conn()
    rows = profiling.run_check(conn, "DQ-08",
                               [s for c, _, s in profiling.CHECKS if c == "DQ-08"][0])
    assert [r["payment_id"] for r in rows] == ["P3008"]


def test_zero_payment_found():
    conn = _conn()
    rows = profiling.run_check(conn, "DQ-09",
                               [s for c, _, s in profiling.CHECKS if c == "DQ-09"][0])
    assert [r["payment_id"] for r in rows] == ["P3009"]


def test_clean_checks_pass():
    conn = _conn()
    all_results = profiling.run_all_profiling(conn)
    # DQ-02, DQ-10, DQ-11 have no planted defects and must pass.
    assert all_results["DQ-02"] == []
    assert all_results["DQ-10"] == []
    assert all_results["DQ-11"] == []


def test_all_eleven_checks_defined():
    assert len(profiling.CHECKS) == 11
    assert [c for c, _, _ in profiling.CHECKS] == ["DQ-%02d" % i for i in range(1, 12)]


def test_reconciliation_matches():
    conn = _conn()
    sql_totals, python_totals, diff = profiling.reconcile_segment_outstanding(conn)
    assert diff < 0.01
    assert sql_totals == python_totals
    # Middle Market segment holds the largest outstanding total.
    assert max(sql_totals, key=sql_totals.get) == "Middle Market"
