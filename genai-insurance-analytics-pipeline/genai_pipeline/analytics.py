"""Analytics: complex SQL, reconciliation, regression, clustering.

Builds the modeling-ready data framework from the staging tables with
multi-table joins, validates and reconciles the results, then fits a
small OLS regression for claim duration and a k-means segmentation of
claims by amount and duration. Pure Python, no ML library required.
"""

import math
import sqlite3

CLAIMS_MART_SQL = """
SELECT c.claim_id, c.policy_id, p.employer, p.product, c.claim_type,
       c.diagnosis_group, c.filed_date, c.duration_days, c.amount,
       c.status, p.premium_monthly, p.lives_covered,
       COALESCE(SUM(pr.premium_paid), 0) AS premium_collected
FROM stg_claims c
JOIN stg_policies p ON p.policy_id = c.policy_id
LEFT JOIN stg_premiums pr ON pr.policy_id = c.policy_id
GROUP BY c.claim_id
"""

LOSS_RATIO_SQL = """
WITH claim_totals AS (
  SELECT p.product AS product,
         COUNT(c.claim_id) AS claims_filed,
         COALESCE(SUM(c.amount), 0) AS claims_paid
  FROM stg_policies p
  LEFT JOIN stg_claims c ON c.policy_id = p.policy_id
  GROUP BY p.product
),
premium_totals AS (
  SELECT p.product AS product,
         COALESCE(SUM(pr.premium_paid), 0) AS premiums_collected
  FROM stg_policies p
  LEFT JOIN stg_premiums pr ON pr.policy_id = p.policy_id
  GROUP BY p.product
)
SELECT c.product, c.claims_filed, c.claims_paid,
       p.premiums_collected,
       CASE WHEN p.premiums_collected = 0 THEN NULL
            ELSE ROUND(c.claims_paid * 1.0 / p.premiums_collected, 4)
       END AS loss_ratio
FROM claim_totals c
JOIN premium_totals p ON p.product = c.product
"""


def build_marts(db_path):
    """Run the mart SQL and reconcile totals. Returns mart rows + checks."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        claims = [dict(r) for r in conn.execute(CLAIMS_MART_SQL)]
        loss = [dict(r) for r in conn.execute(LOSS_RATIO_SQL)]
        staged_claims = conn.execute(
            "SELECT COUNT(*) FROM stg_claims").fetchone()[0]
        staged_amount = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM stg_claims").fetchone()[0]
        mart_amount = sum(r["amount"] for r in claims)
        checks = {
            "claims_row_count_reconciles": len(claims) == staged_claims,
            "claims_amount_reconciles": abs(mart_amount - staged_amount) < 0.01,
            "all_claims_have_policy": all(r["policy_id"] for r in claims),
        }
        return {"claims_mart": claims, "loss_ratio": loss, "checks": checks}
    finally:
        conn.close()


def _mean(values):
    return sum(values) / len(values) if values else 0.0


def _correlation(xs, ys):
    n = len(xs)
    mx, my = _mean(xs), _mean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs)
                    * sum((y - my) ** 2 for y in ys))
    return num / den if den else 0.0


def ols_fit(xs, ys):
    """Ordinary least squares for one predictor. Returns slope/intercept/r2."""
    mx, my = _mean(xs), _mean(ys)
    denom = sum((x - mx) ** 2 for x in xs)
    slope = (sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom
             if denom else 0.0)
    intercept = my - slope * mx
    ss_tot = sum((y - my) ** 2 for y in ys)
    ss_res = sum((y - (intercept + slope * x)) ** 2 for x, y in zip(xs, ys))
    r2 = 1 - ss_res / ss_tot if ss_tot else 0.0
    return {"slope": round(slope, 4), "intercept": round(intercept, 2),
            "r2": round(r2, 4)}


def rank_features(rows):
    """Rank candidate predictors of claim duration by |correlation|."""
    duration = [r["duration_days"] for r in rows]
    candidates = {
        "amount": [r["amount"] for r in rows],
        "lives_covered": [r["lives_covered"] for r in rows],
        "premium_monthly": [r["premium_monthly"] for r in rows],
    }
    ranked = sorted(
        ((name, round(_correlation(vals, duration), 4))
         for name, vals in candidates.items()),
        key=lambda item: abs(item[1]), reverse=True)
    return [{"feature": name, "correlation_with_duration": corr}
            for name, corr in ranked]


def kmeans(points, k=3, iters=50, seed=42):
    """Small deterministic k-means over (amount, duration) points."""
    import random
    rng = random.Random(seed)
    centroids = [points[i] for i in rng.sample(range(len(points)), k)]
    labels = [0] * len(points)
    for _ in range(iters):
        new_labels = []
        for point in points:
            dists = [sum((a - b) ** 2 for a, b in zip(point, c))
                     for c in centroids]
            new_labels.append(dists.index(min(dists)))
        if new_labels == labels:
            break
        labels = new_labels
        for j in range(k):
            members = [p for p, lab in zip(points, labels) if lab == j]
            if members:
                centroids[j] = [sum(col) / len(members)
                                for col in zip(*members)]
    sizes = [labels.count(j) for j in range(k)]
    return {"k": k,
            "centroids": [[round(v, 2) for v in c] for c in centroids],
            "cluster_sizes": sizes}


def analyze(db_path):
    marts = build_marts(db_path)
    rows = marts["claims_mart"]
    amounts = [r["amount"] for r in rows]
    durations = [r["duration_days"] for r in rows]
    regression = ols_fit(amounts, durations)
    features = rank_features(rows)
    segments = kmeans(list(zip(amounts, durations)), k=3)
    approved = [r for r in rows if r["status"] == "approved"]
    return {
        "row_count": len(rows),
        "avg_duration_days": round(_mean(durations), 2),
        "avg_amount": round(_mean(amounts), 2),
        "approval_rate": round(len(approved) / len(rows), 4) if rows else 0.0,
        "loss_ratio_by_product": marts["loss_ratio"],
        "reconciliation": marts["checks"],
        "duration_regression_on_amount": regression,
        "feature_ranking": features,
        "claim_segments": segments,
    }
