"""Customer-facing screening report: what was found, what was quarantined,
and what went wrong — as text and JSON.
"""

from __future__ import annotations

import json

from .pipeline import OrderResult


def build_report(result: OrderResult) -> dict:
    flagged = [r for r in result.records if r["status"] == "FLAGGED"]
    return {
        "order_id": result.order_id,
        "license_number": result.license_number,
        "screening_status": "FLAGGED" if flagged else "CLEAR",
        "records_delivered": len(result.records),
        "records_quarantined": len(result.quarantined),
        "incidents": len(result.incidents),
        "violations": [
            {
                "category": r["violation_category"],
                "date": r["violation_date"],
                "provider": r["provider"],
            }
            for r in result.records
        ],
        "quarantine": result.quarantined,
        "incidents_detail": result.incidents,
    }


def render_text(report: dict) -> str:
    lines = [
        f"Motor Vehicle Record Screening — Order {report['order_id']}",
        f"License: {report['license_number']}  Status: {report['screening_status']}",
        f"Records delivered: {report['records_delivered']}  "
        f"Quarantined: {report['records_quarantined']}  "
        f"Incidents: {report['incidents']}",
        "Violations:",
    ]
    for v in report["violations"]:
        lines.append(
            f"  - {v['category']} on {v['date']} (source: {v['provider']})")
    if not report["violations"]:
        lines.append("  - none")
    if report["quarantine"]:
        lines.append("Quarantined (not delivered, needs source-data fix):")
        for q in report["quarantine"]:
            lines.append(
                f"  - {q['license_number']} from {q['provider']}: {q['reason']}")
    if report["incidents_detail"]:
        lines.append("Incidents:")
        for inc in report["incidents_detail"]:
            lines.append(f"  - {inc['summary']} | root cause: {inc['root_cause']}")
    return "\n".join(lines)


def render_json(report: dict) -> str:
    return json.dumps(report, indent=2)
