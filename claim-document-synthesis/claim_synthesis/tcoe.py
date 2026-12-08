"""Testing Center of Excellence layer: benefits-data validation harness.

Added Dec 8, 2026 for the CVS Health Senior Analyst, Business Analytics
role (Req R1117844, Aetna Testing Center of Excellence). The TCOE job is
validating healthcare claims and benefits data, finding defects, tracing
them to a root cause, and turning the findings into dashboards and
automation opportunities. This module is that shape, in Python, over
seeded synthetic benefits records:

- :func:`validate_benefits_record` checks one record against the business
  rules and returns every violation with field, rule, severity and message.
- :func:`validation_summary` aggregates a run: pass/fail counts, defect
  rate, violations grouped by rule and by field.
- :func:`root_cause_analysis` ranks the rules behind the defects so the
  single largest cause is named, not guessed at.
- :func:`dashboard_rows` emits Power BI-ready rows (metric, dimension,
  value) for the defect and pass-rate dashboards.
- :func:`automation_candidates` flags any rule failing on at least
  ``threshold`` records as an automation opportunity, with a plain-language
  recommendation.

All data is synthetic and seeded. No real member, claim, or benefits data
is used, and nothing here is a claim about any real company or platform.
The HRP and ACAS claims sources named in the posting are not modelled;
the rules here are the generic benefit-code, amount, date and status
checks a validation harness runs before source-specific rules are added.
"""
from __future__ import annotations

import random
from datetime import date

BENEFIT_CODES = ("MEDICAL", "PHARMACY", "DENTAL", "VISION", "BEHAVIORAL")
STATUSES = ("PAID", "PENDING", "DENIED", "ADJUSTED")
REQUIRED_FIELDS = ("member_id", "claim_id", "benefit_code", "service_date",
                   "billed_amount", "paid_amount", "status")


def _parse_date(value: str) -> date | None:
    """Parse an ISO date; None when the value is not a valid date."""
    try:
        year, month, day = (int(part) for part in str(value).split("-"))
        return date(year, month, day)
    except (ValueError, TypeError):
        return None


def validate_benefits_record(record: dict) -> list[dict]:
    """Validate one benefits record. Returns a list of violations (empty = pass).

    Each violation is ``{"field", "rule", "severity", "message"}``.
    Severity is ``"error"`` for a rule that must block the record and
    ``"warning"`` for a rule that needs a human look but does not block it.
    """
    violations: list[dict] = []

    def add(field: str, rule: str, severity: str, message: str) -> None:
        violations.append({"field": field, "rule": rule,
                           "severity": severity, "message": message})

    for field in REQUIRED_FIELDS:
        if record.get(field) in (None, ""):
            add(field, "required_field", "error",
                f"Missing required field: {field}")
    if violations:
        # A record missing required fields cannot be checked further.
        return violations

    if record["benefit_code"] not in BENEFIT_CODES:
        add("benefit_code", "unknown_benefit_code", "error",
            f"Unknown benefit code: {record['benefit_code']!r}")
    service_date = _parse_date(record["service_date"])
    if service_date is None:
        add("service_date", "bad_service_date", "error",
            f"Service date is not a valid YYYY-MM-DD date: "
            f"{record['service_date']!r}")
    billed = record["billed_amount"]
    paid = record["paid_amount"]
    if not isinstance(billed, (int, float)) or billed < 0:
        add("billed_amount", "invalid_billed_amount", "error",
            f"Billed amount must be a non-negative number, got {billed!r}")
    if not isinstance(paid, (int, float)) or paid < 0:
        add("paid_amount", "invalid_paid_amount", "error",
            f"Paid amount must be a non-negative number, got {paid!r}")
    if (isinstance(billed, (int, float)) and isinstance(paid, (int, float))
            and billed >= 0 and paid >= 0 and paid > billed):
        add("paid_amount", "paid_exceeds_billed", "error",
            f"Paid amount {paid} exceeds billed amount {billed}")
    if record["status"] not in STATUSES:
        add("status", "unknown_status", "error",
            f"Unknown claim status: {record['status']!r}")
    if (record["status"] == "DENIED" and isinstance(paid, (int, float))
            and paid > 0):
        add("paid_amount", "paid_on_denied_claim", "warning",
            f"Denied claim carries a paid amount of {paid}")
    submitted = record.get("submitted_date")
    if submitted and service_date is not None:
        submitted_date = _parse_date(submitted)
        if submitted_date is not None and service_date > submitted_date:
            add("service_date", "service_after_submission", "error",
                f"Service date {record['service_date']} is after submission "
                f"date {submitted}")
    return violations


def validation_summary(records: list[dict]) -> dict:
    """Aggregate a validation run over a list of benefits records."""
    results = [(record, validate_benefits_record(record)) for record in records]
    failed = [item for item in results if item[1]]
    violations = [v for _, item in results for v in item]
    by_rule: dict[str, int] = {}
    by_field: dict[str, int] = {}
    for violation in violations:
        by_rule[violation["rule"]] = by_rule.get(violation["rule"], 0) + 1
        by_field[violation["field"]] = by_field.get(violation["field"], 0) + 1
    total = len(records)
    return {
        "total": total,
        "passed": total - len(failed),
        "failed": len(failed),
        "defect_rate": round(len(failed) / total, 4) if total else 0.0,
        "violations": len(violations),
        "by_rule": by_rule,
        "by_field": by_field,
        "failed_claim_ids": [r["claim_id"] for r, item in results if item],
    }


def root_cause_analysis(violations: list[dict]) -> list[dict]:
    """Rank the rules behind the defects, largest share first.

    Each entry is ``{"rule", "count", "share", "fields"}`` where ``fields``
    lists the record fields that rule flagged. An empty input returns [].
    """
    counts: dict[str, dict] = {}
    for violation in violations:
        entry = counts.setdefault(violation["rule"],
                                  {"rule": violation["rule"], "count": 0,
                                   "fields": set()})
        entry["count"] += 1
        entry["fields"].add(violation["field"])
    total = len(violations)
    ranked = sorted(counts.values(), key=lambda e: (-e["count"], e["rule"]))
    return [{"rule": e["rule"], "count": e["count"],
             "share": round(e["count"] / total, 4) if total else 0.0,
             "fields": sorted(e["fields"])} for e in ranked]


def dashboard_rows(summary: dict, root_causes: list[dict]) -> list[dict]:
    """Emit Power BI-ready rows (metric, dimension, value) for dashboards.

    The rows are plain dicts so they can be written to CSV and loaded
    straight into Power BI; this module does not open or drive Power BI.
    """
    rows = [
        {"metric": "records_validated", "dimension": "all", "value": summary["total"]},
        {"metric": "records_passed", "dimension": "all", "value": summary["passed"]},
        {"metric": "records_failed", "dimension": "all", "value": summary["failed"]},
        {"metric": "defect_rate", "dimension": "all", "value": summary["defect_rate"]},
        {"metric": "violations", "dimension": "all", "value": summary["violations"]},
    ]
    for rule, count in sorted(summary["by_rule"].items()):
        rows.append({"metric": "violations_by_rule", "dimension": rule,
                     "value": count})
    for field, count in sorted(summary["by_field"].items()):
        rows.append({"metric": "violations_by_field", "dimension": field,
                     "value": count})
    for cause in root_causes:
        rows.append({"metric": "root_cause_share", "dimension": cause["rule"],
                     "value": cause["share"]})
    return rows


def automation_candidates(violations: list[dict], threshold: int = 3) -> list[dict]:
    """Flag rules failing often enough to be automation opportunities.

    A rule that fails on at least ``threshold`` records is a repeated,
    mechanical check worth automating instead of reviewing by hand.
    """
    counts: dict[str, int] = {}
    for violation in violations:
        counts[violation["rule"]] = counts.get(violation["rule"], 0) + 1
    return [{"rule": rule, "count": count,
             "recommendation": f"Automate the {rule} check: {count} records "
                               f"failed it in this run, so a standing "
                               f"validation rule would catch it before review."}
            for rule, count in sorted(counts.items(), key=lambda kv: -kv[1])
            if count >= threshold]


def generate_benefits_records(count: int = 40, seed: int = 7) -> list[dict]:
    """Generate seeded synthetic benefits records with planted defects.

    Most records are valid. A fixed set of planted defects exercises each
    validation rule at least once, so every run has defects to find and a
    root cause to name. All member ids, claim ids and amounts are invented.
    """
    rng = random.Random(seed)
    records: list[dict] = []
    for i in range(count):
        billed = rng.choice([120, 450, 890, 1750, 3200, 6800])
        paid = billed if rng.random() < 0.7 else round(billed * 0.8, 2)
        records.append({
            "member_id": f"MBR-{2000 + i}",
            "claim_id": f"BCLM-{3000 + i}",
            "benefit_code": rng.choice(BENEFIT_CODES),
            "service_date": f"2026-{rng.randint(1, 10):02d}-{rng.randint(1, 28):02d}",
            "submitted_date": "2026-11-15",
            "billed_amount": billed,
            "paid_amount": paid,
            "status": "PAID" if paid > 0 else "PENDING",
        })
    # Planted defects: one of each rule, at fixed positions, so the run is
    # deterministic and every rule is exercised.
    records[3]["paid_amount"] = records[3]["billed_amount"] + 250
    records[7]["benefit_code"] = "UNKNOWN_CODE"
    records[11]["service_date"] = "2026-13-40"
    records[15]["status"] = "MYSTERY"
    records[19]["paid_amount"] = -50
    records[23]["status"] = "DENIED"
    records[23]["paid_amount"] = 100
    records[27]["service_date"] = "2026-12-01"
    records[27]["submitted_date"] = "2026-11-15"
    records[31]["billed_amount"] = -10
    records[35].pop("member_id")
    return records
