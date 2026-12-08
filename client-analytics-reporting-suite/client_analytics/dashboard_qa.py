"""Dashboard QA: design spec, consistency tests and query timing.

This is the piece a Business Analytics Advisor owns after a dashboard is
built: a written spec (what each KPI means, its grain, who reads it, how
often it refreshes), automated checks that the numbers on the dashboard
reconcile, and timing of the underlying SQL so a slow report is caught
before users feel it. Nothing here opens or drives Tableau, Power BI or
any other BI product: it tests the CSV/HTML dashboard this suite
produces and the SQL behind it.
"""

import csv
import os
import time

# The dashboard spec: one row per KPI shown on the dashboard.
# grain = the level a single row of the KPI represents; audience = who
# reads it; refresh = how often the underlying data is reloaded.
DASHBOARD_SPEC = [
    {"kpi": "Total Volume", "definition": "Sum of valid transaction amounts",
     "grain": "month", "audience": "business users", "refresh": "weekly",
     "filters": "channel, segment"},
    {"kpi": "Transaction Count", "definition": "Count of valid transactions",
     "grain": "month", "audience": "business users", "refresh": "weekly",
     "filters": "channel, segment"},
    {"kpi": "Average Ticket", "definition": "Total volume / transaction count",
     "grain": "month", "audience": "business users", "refresh": "weekly",
     "filters": "channel, segment"},
    {"kpi": "Active Accounts", "definition": "Distinct accounts with a valid transaction",
     "grain": "month", "audience": "business users", "refresh": "weekly",
     "filters": "channel"},
    {"kpi": "MoM Volume Change %", "definition": "Volume change vs previous month, in percent",
     "grain": "month", "audience": "business users", "refresh": "weekly",
     "filters": "channel"},
    {"kpi": "Channel Share %", "definition": "Channel volume / total volume, in percent",
     "grain": "channel", "audience": "business users", "refresh": "weekly",
     "filters": "segment"},
]

SPEC_FIELDS = ["kpi", "definition", "grain", "audience", "refresh", "filters"]

# Budget for the two core KPI queries (seconds). A query slower than
# this is reported as a performance finding, not a failure: it is a
# tuning prompt, and the dashboard still ships.
QUERY_TIME_BUDGET_S = 2.0

MONTHLY_VOLUME_SQL = (
    "SELECT month, COUNT(*) AS n, SUM(amount) AS volume "
    "FROM transactions GROUP BY month ORDER BY month"
)
CHANNEL_VOLUME_SQL = (
    "SELECT channel, COUNT(*) AS n, SUM(amount) AS volume "
    "FROM transactions GROUP BY channel ORDER BY channel"
)


def _close(a, b, tol=0.01):
    return a is not None and b is not None and abs(a - b) <= tol


def check_kpi_consistency(monthly, channels):
    """Reconcile the dashboard's own KPI tables; return issue strings."""
    issues = []
    if not monthly or not channels:
        return ["dashboard KPI tables are empty"]
    monthly_volume = round(sum(r["volume"] for r in monthly), 2)
    channel_volume = round(sum(r["volume"] for r in channels), 2)
    if not _close(monthly_volume, channel_volume):
        issues.append(
            f"monthly total volume {monthly_volume} != channel total "
            f"volume {channel_volume}")
    monthly_txns = sum(r["txn_count"] for r in monthly)
    channel_txns = sum(r["txn_count"] for r in channels)
    if monthly_txns != channel_txns:
        issues.append(
            f"monthly txn count {monthly_txns} != channel txn count {channel_txns}")
    prev = None
    for r in monthly:
        if r["volume"] < 0:
            issues.append(f"negative volume in month {r['month']}")
        expected_ticket = round(r["volume"] / r["txn_count"], 2) if r["txn_count"] else None
        if not _close(r["avg_ticket"], expected_ticket):
            issues.append(
                f"avg ticket mismatch in {r['month']}: {r['avg_ticket']} "
                f"!= {expected_ticket}")
        if prev is None:
            if r.get("volume_change_pct") is not None:
                issues.append(f"first month {r['month']} should have no MoM change")
        else:
            expected_mom = round((r["volume"] - prev) / prev * 100, 2) if prev else None
            if not _close(r.get("volume_change_pct"), expected_mom):
                issues.append(
                    f"MoM change mismatch in {r['month']}: "
                    f"{r.get('volume_change_pct')} != {expected_mom}")
        prev = r["volume"]
    for r in channels:
        if r["volume"] < 0:
            issues.append(f"negative volume in channel {r['channel']}")
    return issues


def time_query(conn, sql, params=None):
    """Run a SQL query and return (rows, elapsed seconds)."""
    start = time.perf_counter()
    rows = conn.execute(sql, params or []).fetchall()
    return rows, time.perf_counter() - start


def check_query_performance(conn):
    """Time the two core KPI queries; return [{query, seconds, over_budget}]."""
    out = []
    for name, sql in (("monthly_volume", MONTHLY_VOLUME_SQL),
                      ("channel_volume", CHANNEL_VOLUME_SQL)):
        _, elapsed = time_query(conn, sql)
        out.append({"query": name, "seconds": round(elapsed, 4),
                    "over_budget": elapsed > QUERY_TIME_BUDGET_S})
    return out


def run_qa(conn, monthly, channels):
    """Run every dashboard QA check; return the report dict."""
    issues = check_kpi_consistency(monthly, channels)
    timings = check_query_performance(conn)
    slow = [t["query"] for t in timings if t["over_budget"]]
    return {"checks_passed": not issues, "issues": issues,
            "query_timings": timings,
            "performance_findings": [
                f"{q} took over the {QUERY_TIME_BUDGET_S}s budget" for q in slow],
            "kpi_count": len(DASHBOARD_SPEC)}


def write_qa_report(path, report):
    """Write the QA report as plain text; return the path."""
    lines = ["Dashboard QA report",
             f"Checks passed: {'YES' if report['checks_passed'] else 'NO'}",
             f"KPIs in spec: {report['kpi_count']}", ""]
    lines.append("Consistency issues:")
    lines += [f"  - {i}" for i in report["issues"]] or ["  - none"]
    lines.append("")
    lines.append("Query timings (seconds):")
    lines += [f"  - {t['query']}: {t['seconds']}s"
              + (" (OVER BUDGET)" if t["over_budget"] else "")
              for t in report["query_timings"]]
    lines.append("")
    lines.append("Performance findings:")
    lines += [f"  - {f}" for f in report["performance_findings"]] or ["  - none"]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")
    return path


def write_spec_csv(path):
    """Write the dashboard spec as a CSV; return the path."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=SPEC_FIELDS)
        w.writeheader()
        for row in DASHBOARD_SPEC:
            w.writerow(row)
    return path
