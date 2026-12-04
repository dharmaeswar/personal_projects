"""KPI reporting for master-data health, compliance, and lifecycle.

KPIs are computed with SQL aggregations over the seeded tables, the same
way an operational BI dashboard would read them: health score per domain,
compliance rate against the quality rules, lifecycle mix, and integration
failure rate from the SAP load log.
"""

from .quality import run_all_rules, quality_score


def domain_health(conn, results=None):
    """Per-domain health: rules passed / rules run and violation counts."""
    if results is None:
        results = run_all_rules(conn)
    domains = {}
    for r in results:
        d = domains.setdefault(r["domain"], {"rules": 0, "passed": 0, "violations": 0})
        d["rules"] += 1
        d["passed"] += 1 if r["passed"] else 0
        d["violations"] += r["violation_count"]
    out = []
    for domain in sorted(domains):
        d = domains[domain]
        out.append(
            {
                "domain": domain,
                "rules_run": d["rules"],
                "rules_passed": d["passed"],
                "violations": d["violations"],
                "health_pct": round(100.0 * d["passed"] / d["rules"], 1),
            }
        )
    return out


def lifecycle_mix(conn):
    """Count of records by lifecycle status per domain table."""
    tables = {"item": "items", "product": "products", "bom": "bom", "sourcing": "sourcing", "logistics": "logistics"}
    mix = {}
    for domain, table in tables.items():
        rows = conn.execute(
            f"SELECT status, COUNT(*) FROM {table} GROUP BY status ORDER BY status"
        ).fetchall()
        mix[domain] = {status: count for status, count in rows}
    return mix


def integration_failure_rate(conn):
    """Failure rate per target domain from the SAP integration log (SQL)."""
    rows = conn.execute(
        "SELECT target_domain, SUM(records_sent), SUM(records_failed) "
        "FROM integration_log GROUP BY target_domain ORDER BY target_domain"
    ).fetchall()
    out = []
    for domain, sent, failed in rows:
        rate = round(100.0 * failed / sent, 2) if sent else 0.0
        out.append({"domain": domain, "sent": sent, "failed": failed, "failure_rate_pct": rate})
    return out


def kpi_summary(conn):
    """One-row-per-KPI summary for the dashboard."""
    results = run_all_rules(conn)
    total_rows = 0
    for table in ("items", "products", "bom", "sourcing", "logistics"):
        total_rows += conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    total_violations = sum(r["violation_count"] for r in results)
    failed_rules = [r for r in results if not r["passed"]]
    return {
        "overall_health_pct": quality_score(results),
        "rules_run": len(results),
        "rules_passed": len(results) - len(failed_rules),
        "rules_failed": len(failed_rules),
        "total_master_data_rows": total_rows,
        "total_violations": total_violations,
        "domains": domain_health(conn, results),
        "lifecycle": lifecycle_mix(conn),
        "integration": integration_failure_rate(conn),
    }
