"""Commercial mart + reconciliation checks over the staged feeds."""

MART_SQL = """
CREATE VIEW IF NOT EXISTS mart_call_activity AS
SELECT c.territory, p.name AS product, p.therapy,
       COUNT(*) AS calls,
       SUM(c.duration_min) AS total_minutes,
       AVG(c.duration_min) AS avg_minutes,
       SUM(c.samples_given) AS total_samples,
       SUM(CASE WHEN c.follow_up = 'yes' THEN 1 ELSE 0 END) AS follow_ups
FROM stg_calls c
JOIN stg_products p ON p.product_id = c.product_id
GROUP BY c.territory, p.name, p.therapy
"""


def build_mart(conn):
    conn.executescript(MART_SQL)
    conn.commit()


def mart_rows(conn):
    cur = conn.execute(
        "SELECT territory, product, therapy, calls, total_minutes, "
        "avg_minutes, total_samples, follow_ups FROM mart_call_activity "
        "ORDER BY territory, product")
    return [dict(zip(["territory", "product", "therapy", "calls", "total_minutes",
                      "avg_minutes", "total_samples", "follow_ups"], row))
            for row in cur.fetchall()]


def reconcile(conn):
    """Check staging vs mart totals. Return a list of {check, status, detail}."""
    checks = []
    staged = conn.execute("SELECT COUNT(*), COALESCE(SUM(duration_min),0), "
                          "COALESCE(SUM(samples_given),0) FROM stg_calls").fetchone()
    mart = conn.execute("SELECT COALESCE(SUM(calls),0), COALESCE(SUM(total_minutes),0), "
                        "COALESCE(SUM(total_samples),0) FROM mart_call_activity").fetchone()
    checks.append({"check": "call row count", "status": "PASS" if staged[0] == mart[0] else "FAIL",
                   "detail": f"staging={staged[0]} mart={mart[0]}"})
    checks.append({"check": "total minutes", "status": "PASS" if staged[1] == mart[1] else "FAIL",
                   "detail": f"staging={staged[1]} mart={mart[1]}"})
    checks.append({"check": "total samples", "status": "PASS" if staged[2] == mart[2] else "FAIL",
                   "detail": f"staging={staged[2]} mart={mart[2]}"})
    orphan = conn.execute(
        "SELECT COUNT(*) FROM stg_calls c LEFT JOIN stg_hcps h ON h.hcp_id = c.hcp_id "
        "WHERE h.hcp_id IS NULL").fetchone()[0]
    checks.append({"check": "orphan calls (no HCP)", "status": "PASS" if orphan == 0 else "FAIL",
                   "detail": f"orphans={orphan}"})
    return checks
