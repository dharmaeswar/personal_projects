"""End-to-end data-quality demo.

Seeds three synthetic datasets with planted defects, runs the quality
framework (rule sets, per-dimension scoring, remediation tickets and
escalation) over each, and writes ``quality_report.txt`` and
``quality_report.json`` next to this file.

All data is synthetic and seeded in this file. Nothing here touches a
real data platform — the rules, scoring and tickets all run in memory
as a local simulation.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from governance.quality import (  # noqa: E402
    QualityRule,
    open_remediations,
    score_dataset,
)

NOW = datetime(2026, 12, 8, 9, 0, 0)

# --- Seeded rows: each dataset has planted defects the rules must catch. ---
CUSTOMERS = [
    {"customer_id": "C-001", "email": "ana@example.com", "age": 34,
     "signup_ts": NOW - timedelta(hours=5), "status": "active", "plan": "standard"},
    {"customer_id": "C-002", "email": "not-an-email", "age": 41,
     "signup_ts": NOW - timedelta(hours=2), "status": "active", "plan": "premium"},
    {"customer_id": "C-003", "email": None, "age": 29,
     "signup_ts": NOW - timedelta(hours=30), "status": "active", "plan": "standard"},
    {"customer_id": "C-001", "email": "ana@example.com", "age": 34,
     "signup_ts": NOW - timedelta(hours=5), "status": "active", "plan": "standard"},
    {"customer_id": "C-005", "email": "bo@example.com", "age": 250,
     "signup_ts": NOW - timedelta(hours=1), "status": "cancelled", "plan": "legacy"},
    {"customer_id": "C-006", "email": "cy@example.com", "age": 52,
     "signup_ts": NOW - timedelta(hours=3), "status": "active", "plan": "standard"},
]

TRANSACTIONS = [
    {"txn_id": "T-100", "customer_id": "C-001", "amount": 120.50,
     "currency": "USD", "txn_ts": NOW - timedelta(hours=1), "settled": True},
    {"txn_id": "T-101", "customer_id": "C-002", "amount": -15.00,
     "currency": "USD", "txn_ts": NOW - timedelta(hours=2), "settled": True},
    {"txn_id": "T-102", "customer_id": "C-003", "amount": 45.00,
     "currency": "EUR", "txn_ts": NOW - timedelta(hours=50), "settled": False},
    {"txn_id": "T-103", "customer_id": "C-005", "amount": 900.00,
     "currency": "USD", "txn_ts": NOW - timedelta(hours=4), "settled": True},
    {"txn_id": "T-104", "customer_id": "C-006", "amount": 60.25,
     "currency": "USD", "txn_ts": NOW - timedelta(hours=6), "settled": True},
]

METER_READINGS = [
    {"meter_id": "M-01", "kwh": 412.5, "read_ts": NOW - timedelta(hours=2),
     "read_date": "2026-12-08", "prev_read_date": "2026-12-07"},
    {"meter_id": "M-02", "kwh": -8.0, "read_ts": NOW - timedelta(hours=3),
     "read_date": "2026-12-08", "prev_read_date": "2026-12-07"},
    {"meter_id": "M-03", "kwh": 388.0, "read_ts": NOW - timedelta(hours=40),
     "read_date": "2026-12-06", "prev_read_date": "2026-12-07"},
    {"meter_id": "M-04", "kwh": 455.0, "read_ts": NOW - timedelta(hours=1),
     "read_date": "2026-12-08", "prev_read_date": "2026-12-07"},
]


def _rules() -> dict:
    return {
        "customers": [
            QualityRule("DQ-C01", "customers", "email", "completeness", "not_null",
                        threshold=0.95, severity="major",
                        description="Email present on every customer record"),
            QualityRule("DQ-C02", "customers", "email", "validity", "matches_regex",
                        threshold=0.95, severity="major",
                        params={"pattern": r"^[^@\s]+@[^@\s]+\.[^@\s]+$"},
                        description="Email matches a mailbox pattern"),
            QualityRule("DQ-C03", "customers", "age", "accuracy", "in_range",
                        threshold=0.98, severity="critical",
                        params={"low": 0, "high": 120},
                        description="Age inside a plausible human range"),
            QualityRule("DQ-C04", "customers", "signup_ts", "timeliness", "fresh",
                        threshold=0.90, severity="minor",
                        params={"max_age_hours": 24},
                        description="Signup ingested within the last 24 hours"),
            QualityRule("DQ-C05", "customers", "customer_id", "uniqueness", "unique",
                        threshold=1.0, severity="critical",
                        description="Customer id is unique across the dataset"),
            QualityRule("DQ-C06", "customers", "plan", "consistency", "cross_column",
                        threshold=0.95, severity="major",
                        params={"predicate": lambda r: not (
                            r["status"] == "cancelled" and r["plan"] == "legacy")},
                        description="Cancelled accounts never carry a legacy plan"),
        ],
        "transactions": [
            QualityRule("DQ-T01", "transactions", "amount", "accuracy", "in_range",
                        threshold=1.0, severity="critical",
                        params={"low": 0, "high": 100000},
                        description="Transaction amount is non-negative"),
            QualityRule("DQ-T02", "transactions", "txn_ts", "timeliness", "fresh",
                        threshold=0.90, severity="major",
                        params={"max_age_hours": 24},
                        description="Transaction ingested within the last 24 hours"),
            QualityRule("DQ-T03", "transactions", "currency", "validity", "in_set",
                        threshold=1.0, severity="major",
                        params={"allowed": ["USD"]},
                        description="Currency is USD for this feed"),
            QualityRule("DQ-T04", "transactions", "txn_id", "uniqueness", "unique",
                        threshold=1.0, severity="critical",
                        description="Transaction id is unique"),
        ],
        "meter_readings": [
            QualityRule("DQ-M01", "meter_readings", "kwh", "accuracy", "in_range",
                        threshold=1.0, severity="critical",
                        params={"low": 0, "high": 10000},
                        description="Meter reading is non-negative"),
            QualityRule("DQ-M02", "meter_readings", "read_ts", "timeliness", "fresh",
                        threshold=0.90, severity="major",
                        params={"max_age_hours": 24},
                        description="Reading ingested within the last 24 hours"),
            QualityRule("DQ-M03", "meter_readings", "read_date", "consistency",
                        "cross_column", threshold=1.0, severity="major",
                        params={"predicate": lambda r: r["read_date"] >= r["prev_read_date"]},
                        description="Read date never precedes the previous read date"),
        ],
    }


def main() -> None:
    datasets = {
        "customers": ("customer-experience", CUSTOMERS),
        "transactions": ("revenue-operations", TRANSACTIONS),
        "meter_readings": ("grid-operations", METER_READINGS),
    }
    rules = _rules()
    lines = ["Data Quality Framework — demo run", f"Reference time: {NOW.isoformat()}", ""]
    payload = {"reference_time": NOW.isoformat(), "datasets": {}}
    for name, (owner, rows) in datasets.items():
        quality = score_dataset(name, owner, rows, rules[name], reference_time=NOW)
        tickets = open_remediations(quality)
        lines.append(
            f"{name}: overall {quality.overall_score:.1%} [{quality.grade}] "
            f"— {len(quality.rule_results)} rules, "
            f"{len(quality.failing_rules)} failing, {len(tickets)} remediation ticket(s)")
        for dim in quality.dimensions:
            lines.append(
                f"  {dim.dimension:<12} {dim.score:.1%} [{dim.grade}] "
                f"({dim.rules_passed}/{dim.rules_run} rules passed)")
        for result in quality.failing_rules:
            lines.append(
                f"  FAIL {result.rule.rule_id} ({result.rule.dimension}, "
                f"{result.rule.severity}): {result.pass_rate:.1%} pass "
                f"(threshold {result.rule.threshold:.0%}) — {result.rule.description}")
        for ticket in tickets:
            aged = ticket.age(5 if ticket.severity == "critical" else 1).escalate()
            lines.append(
                f"  TICKET {aged.ticket_id}: {aged.severity} -> {aged.escalation_level} "
                f"(open {aged.days_open}d, SLA {aged.SLA_DAYS[aged.severity]}d)")
        lines.append("")
        payload["datasets"][name] = {
            "overall_score": round(quality.overall_score, 4),
            "grade": quality.grade,
            "dimensions": {d.dimension: round(d.score, 4) for d in quality.dimensions},
            "failing_rules": [r.rule.rule_id for r in quality.failing_rules],
            "tickets": [{"ticket_id": t.ticket_id, "severity": t.severity,
                         "escalation_level": t.escalation_level} for t in tickets],
        }
    here = Path(__file__).resolve().parent
    (here / "quality_report.txt").write_text("\n".join(lines), encoding="utf-8")
    (here / "quality_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
