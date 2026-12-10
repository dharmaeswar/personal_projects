"""Power BI-ready semantic model export (added Dec 10, 2026).

Turns the checked credit-review data into the shape a Power BI front-end
team consumes: a star schema (one fact, conformed dimensions), a DAX
measures catalogue, warehouse SQL view definitions for the same model,
and a refresh gate that quarantines defective rows instead of letting
them reach a dashboard. All data is synthetic and seeded; nothing here
drives a real Power BI service or warehouse.
"""

import csv
import io
from collections import Counter

DAX_MEASURES = [
    {"measure": "Total Outstanding",
     "dax": "SUM ( fact_loan_review[outstanding_usd] )",
     "definition": "Outstanding balance of clean, rated loans in filter context."},
    {"measure": "Loan Count",
     "dax": "DISTINCTCOUNT ( fact_loan_review[loan_id] )",
     "definition": "Distinct clean loans in filter context."},
    {"measure": "Open Findings",
     "dax": "CALCULATE ( COUNTROWS ( fact_loan_review ), "
            "fact_loan_review[finding_status] IN { \"Open\", \"Overdue\" } )",
     "definition": "Findings still open or overdue, for the DQ dashboard page."},
    {"measure": "Median Cycle Days",
     "dax": "MEDIAN ( fact_loan_review[cycle_days] )",
     "definition": "Median review cycle time in days."},
    {"measure": "Data Quality Score",
     "dax": "DIVIDE ( [Checks Passed], [Checks Run] )",
     "definition": "Share of automated data-quality checks passing at refresh."},
]

WAREHOUSE_SQL = """
-- Star-schema views for the BI semantic model (standard warehouse SQL).
CREATE OR REPLACE VIEW dim_segment AS
SELECT DISTINCT segment AS segment_key, segment FROM clean_loans;
CREATE OR REPLACE VIEW fact_loan_review AS
SELECT l.loan_id, l.segment AS segment_key, l.risk_rating,
       l.outstanding AS outstanding_usd, r.review_id, r.cycle_days,
       r.outcome, f.finding_id, f.severity, f.status AS finding_status
FROM clean_loans l
LEFT JOIN reviews r ON r.loan_id = l.loan_id
LEFT JOIN findings f ON f.review_id = r.review_id;
""".strip()


def clean_rows(dataset):
    """Split loans/findings into publishable rows and quarantined defects.

    A loan is quarantined when its id repeats, its balance is negative,
    or its risk rating is missing; a finding is quarantined when it
    points at a review that does not exist. Quarantined rows are named,
    never silently dropped.
    """
    seen, loans, quarantined = set(), [], []
    for loan in dataset.loans:
        if loan["loan_id"] in seen:
            quarantined.append((loan["loan_id"], "duplicate loan_id"))
        elif loan.get("outstanding") is None or loan["outstanding"] < 0:
            quarantined.append((loan["loan_id"], "negative outstanding"))
        elif loan.get("risk_rating") is None:
            quarantined.append((loan["loan_id"], "missing risk rating"))
        else:
            seen.add(loan["loan_id"])
            loans.append(loan)
    review_ids = {r["review_id"] for r in dataset.reviews}
    findings = []
    for finding in dataset.findings:
        if finding["review_id"] not in review_ids:
            quarantined.append((finding["finding_id"], "orphan finding"))
        else:
            findings.append(finding)
    return loans, findings, quarantined


def build_star_schema(dataset):
    """Fact + dimension tables as lists of row dicts, Power BI-ready."""
    loans, findings, quarantined = clean_rows(dataset)
    reviews_by_loan = {}
    for review in dataset.reviews:
        reviews_by_loan.setdefault(review["loan_id"], []).append(review)
    findings_by_review = {}
    for finding in findings:
        findings_by_review.setdefault(finding["review_id"], []).append(finding)

    fact = []
    for loan in loans:
        for review in reviews_by_loan.get(loan["loan_id"], [None]):
            rows = findings_by_review.get(review["review_id"], [None]) if review else [None]
            for finding in rows:
                fact.append({
                    "loan_id": loan["loan_id"],
                    "segment_key": loan["segment"],
                    "risk_rating": loan["risk_rating"],
                    "outstanding_usd": loan["outstanding"],
                    "review_id": review["review_id"] if review else "",
                    "cycle_days": review["cycle_days"] if review else "",
                    "outcome": review["outcome"] if review else "",
                    "finding_id": finding["finding_id"] if finding else "",
                    "severity": finding["severity"] if finding else "",
                    "finding_status": finding["status"] if finding else "",
                })
    dims = {
        "dim_segment": [{"segment_key": s, "segment": s}
                        for s in sorted({l["segment"] for l in loans})],
        "dim_risk_rating": [{"risk_rating": r}
                            for r in sorted({l["risk_rating"] for l in loans})],
        "dim_severity": [{"severity": s}
                         for s in sorted({f["severity"] for f in findings})],
    }
    return {"fact_loan_review": fact, **dims}, quarantined


def refresh_gate(dataset, checks):
    """Decide whether a scheduled refresh may publish, and what it holds back."""
    _, quarantined = build_star_schema(dataset)
    failed = [c.name for c in checks if not c.passed]
    return {
        "publish_clean_subset": True,
        "quarantined_rows": len(quarantined),
        "quarantine_reasons": dict(Counter(reason for _, reason in quarantined)),
        "failed_checks": failed,
        "checks_run": len(checks),
        "checks_passed": sum(1 for c in checks if c.passed),
    }


def to_csv(rows):
    if not rows:
        return ""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()
