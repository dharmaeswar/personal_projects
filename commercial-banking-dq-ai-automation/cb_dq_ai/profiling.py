"""SQL data-profiling checks, executed as real SQL against SQLite.

Each check is a named SQL query returning the offending rows (or a count).
The same queries run unchanged against any SQL warehouse; SQLite is the
local stand-in, the way the portfolio's other projects run pandas locally
instead of a Spark cluster.
"""

# (check_id, description, sql) — sql returns one row per offending record.
CHECKS = [
    ("DQ-01", "Borrower risk rating must be present",
     "SELECT borrower_id, name, source_system FROM borrowers WHERE risk_rating IS NULL"),
    ("DQ-02", "Loan outstanding amount must be present",
     "SELECT loan_id, source_system FROM loans WHERE outstanding_amt IS NULL"),
    ("DQ-03", "Loan id must be unique",
     "SELECT loan_id, COUNT(*) AS n FROM loans GROUP BY loan_id HAVING n > 1"),
    ("DQ-04", "Outstanding amount must be zero or positive",
     "SELECT loan_id, outstanding_amt, source_system FROM loans WHERE outstanding_amt < 0"),
    ("DQ-05", "Outstanding amount must not exceed commitment",
     "SELECT loan_id, outstanding_amt, commitment_amt, source_system FROM loans "
     "WHERE outstanding_amt > commitment_amt"),
    ("DQ-06", "Maturity date must be after origination date",
     "SELECT loan_id, origination_date, maturity_date, source_system FROM loans "
     "WHERE maturity_date <= origination_date"),
    ("DQ-07", "Every loan must point at a known borrower",
     "SELECT loan_id, borrower_id, source_system FROM loans "
     "WHERE borrower_id NOT IN (SELECT borrower_id FROM borrowers)"),
    ("DQ-08", "Every payment must point at a known loan",
     "SELECT payment_id, loan_id, source_system FROM payments "
     "WHERE loan_id NOT IN (SELECT DISTINCT loan_id FROM loans)"),
    ("DQ-09", "Payment amounts must be positive",
     "SELECT payment_id, amount, source_system FROM payments WHERE amount <= 0"),
    ("DQ-10", "Risk rating must be in the 1-6 scale",
     "SELECT borrower_id, risk_rating FROM borrowers "
     "WHERE risk_rating IS NOT NULL AND (risk_rating < 1 OR risk_rating > 6)"),
    ("DQ-11", "Facility type must be a known type",
     "SELECT loan_id, facility_type FROM loans "
     "WHERE facility_type NOT IN ('Term Loan', 'Revolver', 'CRE')"),
]

# Total-row denominators per check, for failure-rate reporting.
DENOMINATORS = {
    "DQ-01": "SELECT COUNT(*) FROM borrowers",
    "DQ-02": "SELECT COUNT(*) FROM loans",
    "DQ-03": "SELECT COUNT(*) FROM loans",
    "DQ-04": "SELECT COUNT(*) FROM loans",
    "DQ-05": "SELECT COUNT(*) FROM loans",
    "DQ-06": "SELECT COUNT(*) FROM loans",
    "DQ-07": "SELECT COUNT(*) FROM loans",
    "DQ-08": "SELECT COUNT(*) FROM payments",
    "DQ-09": "SELECT COUNT(*) FROM payments",
    "DQ-10": "SELECT COUNT(*) FROM borrowers",
    "DQ-11": "SELECT COUNT(*) FROM loans",
}


def run_check(conn, check_id, sql):
    """Run one profiling check; return the offending rows as dicts."""
    cur = conn.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def run_all_profiling(conn):
    """Run every SQL check; return {check_id: [offending rows]}."""
    return {cid: run_check(conn, cid, sql) for cid, _, sql in CHECKS}


def failure_rate(conn, check_id, offenders):
    total = conn.execute(DENOMINATORS[check_id]).fetchone()[0]
    return (len(offenders) / total) if total else 0.0


def reconcile_segment_outstanding(conn):
    """Reconcile gold-style aggregates two independent ways.

    Way 1: SQL GROUP BY over loans joined to borrowers.
    Way 2: Python sum over the same rows.
    Returns (sql_totals, python_totals, max_abs_diff).
    """
    sql_totals = dict(conn.execute(
        "SELECT b.segment, SUM(l.outstanding_amt) FROM loans l "
        "JOIN borrowers b ON b.borrower_id = l.borrower_id "
        "GROUP BY b.segment").fetchall())
    python_totals = {}
    for segment, borrower_id, amt in conn.execute(
            "SELECT b.segment, l.borrower_id, l.outstanding_amt "
            "FROM loans l JOIN borrowers b ON b.borrower_id = l.borrower_id"):
        python_totals[segment] = python_totals.get(segment, 0.0) + amt
    diff = max((abs(sql_totals[s] - python_totals[s]) for s in sql_totals), default=0.0)
    return sql_totals, python_totals, diff
