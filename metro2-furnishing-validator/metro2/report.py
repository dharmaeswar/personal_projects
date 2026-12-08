"""Metro 2 furnishing validator: defect report and evidence artifacts.

The report sizes every defect (accounts affected, share of the file),
names the rule and the field, and separates blocking defects — the
ones that stop transmission — from warnings, so the furnishing team
can contain, correct and evidence the fix before the next cycle.
"""

BLOCKING_RULES = {
    "R03 account status is a valid Metro 2 code",
    "R04 payment rating is a valid Metro 2 code",
    "R05 payment history profile is 24 valid characters",
    "R06 derogatory status carries a date of first delinquency",
    "R07 amount past due cannot exceed current balance",
    "R08 current/paid account carries no amount past due",
    "R09 date of first delinquency is on/before the information date",
    "R11 dates are ordered: opened and last payment on/before info date",
}


def defect_report(results, record_count):
    """Summarize validation results into a defect report dict."""
    failed = [r for r in results if not r["passed"]]
    blocking = [r for r in failed if r["rule"] in BLOCKING_RULES]
    warnings = [r for r in failed if r["rule"] not in BLOCKING_RULES]
    affected = sorted({r["account"] for r in failed})
    return {
        "records_checked": record_count,
        "rules_run": len(results),
        "checks_passed": len(results) - len(failed),
        "defects": len(failed),
        "blocking": len(blocking),
        "warnings": len(warnings),
        "accounts_affected": len(affected),
        "share_affected": (len(affected) / record_count
                           if record_count else 0.0),
        "blocking_list": blocking,
        "warning_list": warnings,
        "failed": failed,
    }


def render_text_report(report, variances, dispute_summary, parse_errors):
    """Render the human-readable furnishing report."""
    lines = [
        "METRO 2 FURNISHING REPORT",
        f"Records checked: {report['records_checked']}",
        f"Rules run: {report['rules_run']}",
        f"Checks passed: {report['checks_passed']}",
        f"Defects: {report['defects']} "
        f"(blocking {report['blocking']}, warnings {report['warnings']})",
        f"Accounts affected: {report['accounts_affected']} "
        f"({report['share_affected']:.1%} of the file)",
        "",
        "BLOCKING DEFECTS",
    ]
    for item in report["blocking_list"]:
        lines.append(f"- {item['account']}: {item['rule']} — {item['detail']}")
    if not report["blocking_list"]:
        lines.append("- none")
    lines.append("")
    lines.append("WARNINGS")
    for item in report["warning_list"]:
        lines.append(f"- {item['account']}: {item['rule']} — {item['detail']}")
    if not report["warning_list"]:
        lines.append("- none")
    lines.append("")
    lines.append(f"RECONCILIATION VARIANCES: {len(variances)}")
    for item in variances:
        lines.append(
            f"- {item['account']}: {item['kind']} ({item['field']}) — "
            f"furnished {item['furnished']}, servicing {item['servicing']}")
    if not variances:
        lines.append("- none")
    lines.append("")
    lines.append(
        f"DISPUTES: {dispute_summary['total']} total, "
        f"{dispute_summary['open']} open, "
        f"{dispute_summary['closed']} closed, "
        f"{dispute_summary['overdue']} overdue")
    for item in dispute_summary["overdue_list"]:
        lines.append(
            f"- OVERDUE {item['dispute_id']} ({item['type']}) "
            f"account {item['account']}, due {item['due']}")
    lines.append("")
    lines.append(f"PARSE ERRORS: {len(parse_errors)}")
    for item in parse_errors:
        lines.append(f"- line {item['line']}: {item['error']}")
    if not parse_errors:
        lines.append("- none")
    return "\n".join(lines) + "\n"
