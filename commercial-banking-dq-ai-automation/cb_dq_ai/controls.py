"""Data-quality control framework: controls, runs, quarantine, DQ score.

A control wraps one SQL profiling check with its owner, severity and the
critical asset it guards. A run executes every control, quarantines the
offending rows (they are listed, never silently dropped), and scores the
run. Controls are the unit a governance team reviews; the SQL underneath
is the unit an engineer debugs.
"""

from .profiling import CHECKS, DENOMINATORS, run_check

# check_id -> (asset, owner/steward, severity, category)
CONTROL_META = {
    "DQ-01": ("borrowers.risk_rating", "Credit Risk Steward", "high", "completeness"),
    "DQ-02": ("loans.outstanding_amt", "Loan Operations Steward", "high", "completeness"),
    "DQ-03": ("loans.loan_id", "Data Engineering", "critical", "uniqueness"),
    "DQ-04": ("loans.outstanding_amt", "Loan Operations Steward", "critical", "validity"),
    "DQ-05": ("loans.outstanding_amt", "Loan Operations Steward", "high", "validity"),
    "DQ-06": ("loans.maturity_date", "Loan Operations Steward", "medium", "validity"),
    "DQ-07": ("loans.borrower_id", "Data Engineering", "critical", "referential integrity"),
    "DQ-08": ("payments.loan_id", "Data Engineering", "high", "referential integrity"),
    "DQ-09": ("payments.amount", "Loan Operations Steward", "medium", "validity"),
    "DQ-10": ("borrowers.risk_rating", "Credit Risk Steward", "medium", "validity"),
    "DQ-11": ("loans.facility_type", "Data Engineering", "low", "validity"),
}

DESCRIPTIONS = {cid: desc for cid, desc, _ in CHECKS}
SQL = {cid: sql for cid, _, sql in CHECKS}


class ControlResult:
    def __init__(self, check_id, offenders, total_rows):
        self.check_id = check_id
        self.offenders = offenders
        self.total_rows = total_rows
        self.asset, self.owner, self.severity, self.category = CONTROL_META[check_id]
        self.description = DESCRIPTIONS[check_id]

    @property
    def passed(self):
        return len(self.offenders) == 0

    @property
    def failure_rate(self):
        return len(self.offenders) / self.total_rows if self.total_rows else 0.0

    def to_dict(self):
        return {
            "check_id": self.check_id,
            "description": self.description,
            "asset": self.asset,
            "owner": self.owner,
            "severity": self.severity,
            "category": self.category,
            "passed": self.passed,
            "offending_rows": len(self.offenders),
            "total_rows": self.total_rows,
            "failure_rate": round(self.failure_rate, 4),
            "offenders": self.offenders,
        }


def run_controls(conn):
    """Execute every control against the database; return [ControlResult]."""
    results = []
    for check_id, _, sql in CHECKS:
        offenders = run_check(conn, check_id, sql)
        total = conn.execute(DENOMINATORS[check_id]).fetchone()[0]
        results.append(ControlResult(check_id, offenders, total))
    return results


def dq_score(results):
    """Share of controls passing — the headline data-quality score."""
    if not results:
        return 0.0
    return sum(1 for r in results if r.passed) / len(results)


def quarantine(results):
    """Rows that failed a control, grouped by check, for steward review.

    Quarantine lists bad rows; it never deletes them and never rewrites
    source values. A quarantined row stays out of downstream aggregates
    until a steward clears it.
    """
    return {r.check_id: r.offenders for r in results if not r.passed}


def failing_by_severity(results):
    counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for r in results:
        if not r.passed:
            counts[r.severity] += len(r.offenders)
    return counts
