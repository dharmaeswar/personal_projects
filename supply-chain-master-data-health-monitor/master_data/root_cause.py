"""Root-cause analysis for master-data anomalies and integration failures.

Each violation is classified into a cause by SQL patterns, then grouped
so a data steward sees which systemic cause drives the most damage and
which downstream outcome it threatens. Causes are derived from the data
itself (missing reference, missing value, invalid value, stale sync,
unreleased lifecycle state), not assigned by hand per row.
"""

CAUSE_LABELS = {
    "missing_reference": "Referenced master record does not exist",
    "missing_value": "Required field is blank",
    "invalid_value": "Value outside the allowed set or range",
    "stale_sync": "Record not synced from SAP within 7 days",
    "unreleased_state": "Record still in DRAFT, never released",
}

# Which rule ids map to which systemic cause.
RULE_CAUSES = {
    "DQ-01": "missing_value",
    "DQ-02": "missing_value",
    "DQ-05": "missing_value",
    "DQ-11": "missing_value",
    "DQ-03": "invalid_value",
    "DQ-10": "invalid_value",
    "DQ-13": "invalid_value",
    "DQ-14": "invalid_value",
    "DQ-16": "invalid_value",
    "DQ-06": "missing_reference",
    "DQ-08": "missing_reference",
    "DQ-09": "missing_reference",
    "DQ-12": "missing_reference",
    "DQ-15": "missing_reference",
    "DQ-17": "stale_sync",
    "DQ-18": "stale_sync",
    "DQ-04": "unreleased_state",
    "DQ-07": "unreleased_state",
}

DOWNSTREAM_IMPACT = {
    "missing_reference": "Orders, BOM explosions, and plans can fail on a key that resolves to nothing.",
    "missing_value": "Reports and downstream loads drop or misclassify the record.",
    "invalid_value": "Planning and logistics calculations use a value the business never approved.",
    "stale_sync": "Decisions are made on a snapshot that no longer matches SAP.",
    "unreleased_state": "Unreleased records leak into planning if a filter forgets the status check.",
}


def classify_violations(results):
    """Group rule results by systemic cause with counts and rule ids."""
    grouped = {}
    for r in results:
        if r["passed"]:
            continue
        cause = RULE_CAUSES.get(r["id"], "invalid_value")
        entry = grouped.setdefault(cause, {"violations": 0, "rules": [], "examples": []})
        entry["violations"] += r["violation_count"]
        entry["rules"].append(r["id"])
        entry["examples"].extend(r["offenders"][:3])
    out = []
    for cause in sorted(grouped, key=lambda c: -grouped[c]["violations"]):
        entry = grouped[cause]
        out.append(
            {
                "cause": cause,
                "label": CAUSE_LABELS[cause],
                "violations": entry["violations"],
                "rules": sorted(entry["rules"]),
                "examples": entry["examples"][:3],
                "downstream_impact": DOWNSTREAM_IMPACT[cause],
            }
        )
    return out


def integration_root_causes(conn):
    """Group SAP integration failures by failure reason with totals (SQL)."""
    rows = conn.execute(
        "SELECT failure_reason, SUM(records_failed), COUNT(*) "
        "FROM integration_log WHERE records_failed > 0 "
        "GROUP BY failure_reason ORDER BY SUM(records_failed) DESC"
    ).fetchall()
    return [
        {"failure_reason": reason, "records_failed": failed, "runs": runs}
        for reason, failed, runs in rows
    ]


def top_cause(results):
    """The single cause with the most violations, or None if all rules pass."""
    grouped = classify_violations(results)
    return grouped[0] if grouped else None
