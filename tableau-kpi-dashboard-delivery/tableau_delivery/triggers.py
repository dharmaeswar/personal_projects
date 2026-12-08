"""Member trigger reports for health-navigation outreach (Stella-style).

From the validated claims mart, score every member on paid cost, claim
frequency, denials and recent activity, then tier them into outreach
priorities: High / Medium / Low. This is the trigger-report step the
Stella role describes: identify members for clinical intervention,
outreach and navigation support, then hand the ranked list to nurses
and engagement campaigns.

Quarantined claims never enter a score. The modeled savings figure is
a clearly-labelled assumption (10% of flagged members' paid cost), not
a measured outcome; it stands in for a navigation program's
cost-avoidance math until real program data replaces it.
"""

SAVINGS_RATE = 0.10
HIGH_CUTOFF = 8.0
MEDIUM_CUTOFF = 4.0


def member_trigger_scores(conn):
    """One row per member: claim counts, paid cost, denials, tier.

    Score = paid / 500 + 0.5 per claim + 2 per denial + 1 if the member
    had a claim in the latest month. Tier: High at 8+, Medium at 4+,
    otherwise Low. Rows are sorted by score, highest first.
    """
    from tableau_delivery.kpi import valid_claim_ids

    bad = valid_claim_ids(conn)
    placeholders = ",".join("?" for _ in bad)
    filt = f" AND claim_id NOT IN ({placeholders})" if bad else ""
    params = tuple(bad)
    latest = conn.execute("SELECT MAX(month) FROM claims").fetchone()[0]
    sql = f"""
        SELECT m.member_id AS member_id, m.product_line AS product_line,
               m.channel AS channel,
               COUNT(*) AS claims,
               ROUND(SUM(CASE WHEN c.status = 'paid' THEN c.paid_amount
                              ELSE 0 END), 2) AS paid,
               SUM(CASE WHEN c.status = 'denied' THEN 1 ELSE 0 END)
                   AS denied,
               COUNT(DISTINCT c.month) AS months_active,
               ROUND(SUM(CASE WHEN c.status = 'paid'
                               AND c.month = ? THEN c.paid_amount
                              ELSE 0 END), 2) AS recent_paid
        FROM claims c JOIN members m ON m.member_id = c.member_id
        WHERE 1 = 1 {filt}
        GROUP BY m.member_id, m.product_line, m.channel
        ORDER BY paid DESC
    """
    cur = conn.execute(sql, (latest,) + params)
    cols = [d[0] for d in cur.description]
    rows = []
    for r in cur.fetchall():
        d = dict(zip(cols, r))
        score = round(d["paid"] / 500.0 + 0.5 * d["claims"]
                      + 2.0 * d["denied"]
                      + (1.0 if d["recent_paid"] > 0 else 0.0), 2)
        tier = ("High" if score >= HIGH_CUTOFF else
                "Medium" if score >= MEDIUM_CUTOFF else "Low")
        d["score"] = score
        d["tier"] = tier
        rows.append(d)
    rows.sort(key=lambda d: d["score"], reverse=True)
    return rows


def trigger_summary(scores):
    """Tier counts, flagged paid cost and the modelled savings estimate."""
    by_tier = {"High": 0, "Medium": 0, "Low": 0}
    high_paid = 0.0
    for s in scores:
        by_tier[s["tier"]] += 1
        if s["tier"] == "High":
            high_paid += s["paid"]
    high_paid = round(high_paid, 2)
    return {
        "members_scored": len(scores),
        "high_priority": by_tier["High"],
        "medium_priority": by_tier["Medium"],
        "low_priority": by_tier["Low"],
        "high_priority_paid": high_paid,
        "modelled_savings_10pct": round(SAVINGS_RATE * high_paid, 2),
    }


def trigger_report(conn):
    """Return (ranked member scores, summary dict) for the trigger report."""
    scores = member_trigger_scores(conn)
    return scores, trigger_summary(scores)
