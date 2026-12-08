"""KPI SQL over the claims mart, with validation and reconciliation.

KPIs: paid claims, total paid, cost per member per month (PMPM),
denial rate, average paid per claim, and month-over-month PMPM change
via a LAG() window function. Bad rows are quarantined first and never
enter a KPI. Python aggregates are reconciled against the SQL ones;
the run fails on any mismatch over 0.01.
"""

TOLERANCE = 0.01


def validate_claims(conn):
    """Quarantine bad claims; return the list of (claim_id, reason)."""
    cur = conn.cursor()
    cur.execute("DELETE FROM exceptions")
    bad = []
    seen = set()
    for row in cur.execute(
            "SELECT claim_id, member_id, paid_amount FROM claims").fetchall():
        claim_id, member_id, paid = row
        reason = None
        if paid < 0:
            reason = "negative paid amount"
        elif claim_id in seen:
            reason = "duplicate claim id"
        elif cur.execute("SELECT 1 FROM members WHERE member_id = ?",
                         (member_id,)).fetchone() is None:
            reason = "unknown member"
        seen.add(claim_id)
        if reason:
            bad.append((claim_id, reason))
    cur.executemany("INSERT INTO exceptions (claim_id, reason, detail)"
                    " VALUES (?, ?, '')", bad)
    conn.commit()
    return bad


def valid_claim_ids(conn):
    bad = {r[0] for r in conn.execute("SELECT claim_id FROM exceptions")}
    return bad


def _valid_filter(bad):
    if not bad:
        return ""
    placeholders = ",".join("?" for _ in bad)
    return f" AND claim_id NOT IN ({placeholders})", tuple(bad)


def kpi_by_product(conn):
    """One row per product line: claims, paid, PMPM, denial rate, MoM %."""
    bad = valid_claim_ids(conn)
    filt, params = _valid_filter(bad) if bad else ("", ())
    sql = f"""
        WITH monthly AS (
            SELECT c.claim_type AS product_line, c.month AS month,
                   COUNT(*) AS claims,
                   SUM(CASE WHEN c.status = 'paid' THEN c.paid_amount ELSE 0 END)
                       AS paid,
                   SUM(CASE WHEN c.status = 'denied' THEN 1 ELSE 0 END)
                       AS denied,
                   COUNT(DISTINCT c.member_id) AS members
            FROM claims c
            WHERE 1 = 1 {filt}
            GROUP BY c.claim_type, c.month
        ),
        with_pmpm AS (
            SELECT product_line, month, claims, paid, denied, members,
                   paid / NULLIF(members, 0) AS pmpm,
                   1.0 * denied / NULLIF(claims, 0) AS denial_rate
            FROM monthly
        ),
        with_mom AS (
            SELECT product_line, month, claims, paid, denied, members,
                   pmpm, denial_rate,
                   LAG(pmpm) OVER (PARTITION BY product_line ORDER BY month)
                       AS prev_pmpm
            FROM with_pmpm
        )
        SELECT product_line,
               SUM(claims) AS claims, ROUND(SUM(paid), 2) AS paid,
               ROUND(AVG(pmpm), 2) AS avg_pmpm,
               ROUND(AVG(denial_rate), 4) AS denial_rate,
               ROUND(100.0 * (AVG(pmpm) - AVG(prev_pmpm))
                     / NULLIF(AVG(prev_pmpm), 0), 2) AS mom_pmpm_pct
        FROM with_mom GROUP BY product_line ORDER BY paid DESC
    """
    cur = conn.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def kpi_by_channel(conn):
    bad = valid_claim_ids(conn)
    filt, params = _valid_filter(bad) if bad else ("", ())
    sql = f"""
        SELECT m.channel AS channel,
               COUNT(*) AS claims,
               ROUND(SUM(CASE WHEN c.status = 'paid' THEN c.paid_amount
                              ELSE 0 END), 2) AS paid,
               ROUND(AVG(CASE WHEN c.status = 'paid' THEN c.paid_amount
                              ELSE NULL END), 2) AS avg_paid_per_claim,
               ROUND(1.0 * SUM(CASE WHEN c.status = 'denied' THEN 1 ELSE 0 END)
                     / COUNT(*), 4) AS denial_rate
        FROM claims c JOIN members m ON m.member_id = c.member_id
        WHERE 1 = 1 {filt}
        GROUP BY m.channel ORDER BY paid DESC
    """
    cur = conn.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def pmpm_trend(conn):
    bad = valid_claim_ids(conn)
    filt, params = _valid_filter(bad) if bad else ("", ())
    sql = f"""
        WITH monthly AS (
            SELECT c.month AS month,
                   SUM(CASE WHEN c.status = 'paid' THEN c.paid_amount ELSE 0 END)
                       AS paid,
                   COUNT(DISTINCT c.member_id) AS members
            FROM claims c WHERE 1 = 1 {filt} GROUP BY c.month
        )
        SELECT month, ROUND(paid / NULLIF(members, 0), 2) AS pmpm,
               ROUND(100.0 * (paid / NULLIF(members, 0)
                     - LAG(paid / NULLIF(members, 0))
                       OVER (ORDER BY month))
                     / NULLIF(LAG(paid / NULLIF(members, 0))
                       OVER (ORDER BY month), 0), 2) AS mom_pct
        FROM monthly ORDER BY month
    """
    cur = conn.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def variance_vs_target(conn):
    """PMPM vs the target PMPM, by product line (latest month)."""
    bad = valid_claim_ids(conn)
    filt, params = _valid_filter(bad) if bad else ("", ())
    sql = f"""
        SELECT c.claim_type AS product_line,
               ROUND(SUM(CASE WHEN c.status = 'paid' THEN c.paid_amount ELSE 0 END)
                     / NULLIF(COUNT(DISTINCT c.member_id), 0), 2) AS pmpm,
               t.target_pmpm AS target_pmpm,
               ROUND(100.0 * (SUM(CASE WHEN c.status = 'paid' THEN c.paid_amount
                                        ELSE 0 END)
                     / NULLIF(COUNT(DISTINCT c.member_id), 0) - t.target_pmpm)
                     / t.target_pmpm, 2) AS variance_pct
        FROM claims c
        JOIN pmpm_targets t
          ON t.product_line = c.claim_type AND t.month = c.month
        WHERE c.month = (SELECT MAX(month) FROM claims) {filt}
        GROUP BY c.claim_type, t.target_pmpm ORDER BY variance_pct DESC
    """
    cur = conn.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def reconcile_python_vs_sql(conn):
    """Recompute total paid in Python and in SQL; list mismatches."""
    bad = valid_claim_ids(conn)
    rows = conn.execute(
        "SELECT claim_id, paid_amount, status FROM claims").fetchall()
    py_total = round(sum(p for cid, p, s in rows
                         if s == "paid" and cid not in bad), 2)
    if bad:
        placeholders = ",".join("?" for _ in bad)
        sql_total = conn.execute(
            f"SELECT ROUND(SUM(paid_amount), 2) FROM claims"
            f" WHERE status = 'paid' AND claim_id NOT IN ({placeholders})",
            tuple(bad)).fetchone()[0]
    else:
        sql_total = conn.execute(
            "SELECT ROUND(SUM(paid_amount), 2) FROM claims"
            " WHERE status = 'paid'").fetchone()[0]
    if abs((py_total or 0) - (sql_total or 0)) > TOLERANCE:
        return [f"total paid mismatch: python {py_total} vs sql {sql_total}"]
    return []
