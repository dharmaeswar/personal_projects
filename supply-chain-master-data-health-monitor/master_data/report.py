"""Operational reporting: dashboard text, KPI CSV, and exception report.

The dashboard is the BI output a data steward reads each morning: overall
health, per-domain health, lifecycle mix, and integration failure rates.
The exception report lists every violating record with its rule, domain,
and recommended fix so stewards can work the queue instead of re-querying.
"""

import csv

from .kpi import kpi_summary
from .quality import run_all_rules
from .root_cause import classify_violations, integration_root_causes

FIX_BY_RULE = {
    "DQ-01": "Ask the item owner to enter a description.",
    "DQ-02": "Ask the item owner to enter a unit of measure.",
    "DQ-03": "Correct the plant code to PLT-SC1 or PLT-SC2, or register the new plant.",
    "DQ-04": "Release the item or move it to OBSOLETE / PHASED_OUT.",
    "DQ-05": "Ask the product owner to enter a description.",
    "DQ-06": "Create the missing item or point the product at an existing item.",
    "DQ-07": "Release the product or move it to OBSOLETE / PHASED_OUT.",
    "DQ-08": "Create the missing component item or remove the BOM line.",
    "DQ-09": "Create the missing parent item or remove the BOM.",
    "DQ-10": "Correct the component quantity to a positive number.",
    "DQ-11": "Assign a supplier to the sourcing row.",
    "DQ-12": "Create the missing item or point the sourcing row at an existing item.",
    "DQ-13": "Correct the lead time to a positive number of days.",
    "DQ-14": "Correct the lane plant code to a known plant.",
    "DQ-15": "Create the missing item or point the lane at an existing item.",
    "DQ-16": "Correct transit days to a positive number.",
    "DQ-17": "Re-run the SAP item sync and check the load job.",
    "DQ-18": "Re-run the SAP BOM sync and check the load job.",
}


def build_dashboard_text(conn):
    """Render the health dashboard as plain text."""
    summary = kpi_summary(conn)
    lines = [
        "SUPPLY CHAIN MASTER DATA HEALTH DASHBOARD",
        f"Overall health: {summary['overall_health_pct']}% "
        f"({summary['rules_passed']}/{summary['rules_run']} rules passing)",
        f"Master data rows checked: {summary['total_master_data_rows']}",
        f"Total violations: {summary['total_violations']}",
        "",
        "Health by domain:",
    ]
    for d in summary["domains"]:
        lines.append(
            f"  {d['domain']:10} {d['health_pct']:5}%  "
            f"{d['rules_passed']}/{d['rules_run']} rules, {d['violations']} violations"
        )
    lines.append("")
    lines.append("Lifecycle mix (ACTIVE / OBSOLETE / PHASED_OUT / DRAFT):")
    for domain in sorted(summary["lifecycle"]):
        mix = summary["lifecycle"][domain]
        parts = ", ".join(f"{s}={n}" for s, n in sorted(mix.items()))
        lines.append(f"  {domain:10} {parts}")
    lines.append("")
    lines.append("SAP integration failure rate by domain:")
    for row in summary["integration"]:
        lines.append(
            f"  {row['domain']:10} {row['failure_rate_pct']:5}%  "
            f"{row['failed']}/{row['sent']} records failed"
        )
    return "\n".join(lines) + "\n"


def build_kpi_rows(conn):
    """KPI rows for the CSV export: one row per domain plus the overall row."""
    summary = kpi_summary(conn)
    rows = [
        {
            "domain": "overall",
            "health_pct": summary["overall_health_pct"],
            "rules_passed": summary["rules_passed"],
            "rules_run": summary["rules_run"],
            "violations": summary["total_violations"],
        }
    ]
    for d in summary["domains"]:
        rows.append(
            {
                "domain": d["domain"],
                "health_pct": d["health_pct"],
                "rules_passed": d["rules_passed"],
                "rules_run": d["rules_run"],
                "violations": d["violations"],
            }
        )
    return rows


def build_exceptions(conn):
    """One exception row per violating record, with the recommended fix."""
    results = run_all_rules(conn)
    exceptions = []
    for r in results:
        for key in r["offenders"]:
            exceptions.append(
                {
                    "rule_id": r["id"],
                    "domain": r["domain"],
                    "rule_name": r["name"],
                    "record_key": key,
                    "recommended_fix": FIX_BY_RULE.get(r["id"], "Review with the data steward."),
                }
            )
    return exceptions


def write_kpi_csv(conn, path):
    rows = build_kpi_rows(conn)
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["domain", "health_pct", "rules_passed", "rules_run", "violations"]
        )
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def write_exception_csv(conn, path):
    rows = build_exceptions(conn)
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["rule_id", "domain", "rule_name", "record_key", "recommended_fix"]
        )
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def build_root_cause_text(conn):
    """Render the root-cause findings as plain text."""
    results = run_all_rules(conn)
    causes = classify_violations(results)
    lines = ["ROOT CAUSE ANALYSIS — MASTER DATA ANOMALIES", ""]
    if not causes:
        lines.append("No violations found. All data-quality rules pass.")
        return "\n".join(lines) + "\n"
    for c in causes:
        lines.append(f"{c['cause']} — {c['label']}")
        lines.append(f"  Violations: {c['violations']} (rules: {', '.join(c['rules'])})")
        lines.append(f"  Examples: {', '.join(c['examples'])}")
        lines.append(f"  Downstream impact: {c['downstream_impact']}")
        lines.append("")
    lines.append("SAP integration failures by reason:")
    for row in integration_root_causes(conn):
        lines.append(
            f"  {row['failure_reason']}: {row['records_failed']} records failed "
            f"across {row['runs']} run(s)"
        )
    return "\n".join(lines) + "\n"
