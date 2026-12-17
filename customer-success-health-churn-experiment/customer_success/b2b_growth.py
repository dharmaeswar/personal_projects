"""B2B growth: PQL/MQL scoring, account LTV, cohort net retention.

Added for OpenArt Data Scientist (B2B) role (Dec 17, 2026). Synthetic,
seeded account data with planted conversion/retention signals, so every
estimate can be checked against known truth. Not real OpenArt data and
not a claim of production B2B/SaaS experience. Standard library only;
reuses the from-scratch logistic regression in propensity.py.
"""
import math
import random

from . import propensity


def _sigmoid(x):
    return 1.0 / (1.0 + math.exp(-x)) if x > -30 else 0.0


def generate_accounts(n=3000, seed=42):
    """Seeded synthetic B2B accounts.

    Product signals (active seats, usage, team invites) plant PQL
    conversion; marketing signals (content, firmographics, intent)
    plant MQL conversion. Monthly revenue and monthly retention plant
    account LTV. Signup cohort (0-11) plants cohort curves.
    """
    rng = random.Random(seed)
    accounts = []
    for i in range(n):
        seats = max(1, int(rng.lognormvariate(1.6, 0.8)))
        usage = max(0.0, rng.gauss(50, 25))          # events / seat / month
        invites = max(0, int(rng.gauss(seats * 0.4, 3)))
        firmographic = rng.random()                  # ICP fit 0-1
        content = max(0, int(rng.gauss(4, 3)))       # content engagements
        intent = rng.random()                        # third-party intent 0-1
        p_pql = _sigmoid(-3.2 + 0.05 * seats + 0.03 * usage
                         + 0.12 * invites + 0.8 * firmographic)
        p_mql = _sigmoid(-3.0 + 0.25 * content + 1.2 * firmographic
                          + 1.0 * intent)
        converted = 1 if rng.random() < p_pql else 0
        mql_converted = 1 if rng.random() < p_mql else 0
        monthly_revenue = round(49 + 18 * seats + rng.gauss(0, 30), 2)
        monthly_revenue = max(29.0, monthly_revenue)
        # Better product fit retains better; planted, checkable.
        monthly_retention = min(0.99, max(0.80,
            0.86 + 0.001 * usage + 0.04 * firmographic + rng.gauss(0, 0.01)))
        accounts.append({
            "account_id": i, "seats": seats, "usage_per_seat": round(usage, 2),
            "team_invites": invites, "firmographic_fit": round(firmographic, 3),
            "content_engagements": content, "intent_score": round(intent, 3),
            "converted": converted, "mql_converted": mql_converted,
            "monthly_revenue": monthly_revenue,
            "monthly_retention": round(monthly_retention, 4),
            "cohort": i % 12,  # signup month cohort 0-11
            "true_p_pql": round(p_pql, 4), "true_p_mql": round(p_mql, 4),
        })
    return accounts


PQL_FEATURES = ["seats", "usage_per_seat", "team_invites", "firmographic_fit"]
MQL_FEATURES = ["content_engagements", "firmographic_fit", "intent_score"]


def _matrix(accounts, features):
    return [[float(a[f]) for f in features] for a in accounts]


def score_model(accounts, features, label):
    """Train/test split, fit logistic, return model + held-out metrics."""
    rows, labels = _matrix(accounts, features), [a[label] for a in accounts]
    tr, tr_y, te, te_y = propensity.train_test_split(rows, labels)
    model = propensity.train_logistic(tr, tr_y)
    metrics = propensity.evaluate(model, te, te_y)
    scores = propensity.predict_proba(model, rows)
    return model, scores, metrics


def calibration(labels, scores, bins=5):
    """Mean predicted vs observed rate per score bin (calibration check)."""
    order = sorted(range(len(scores)), key=lambda i: scores[i])
    out, size = [], max(1, len(order) // bins)
    for b in range(bins):
        idx = order[b * size:(b + 1) * size] if b < bins - 1 else order[b * size:]
        if idx:
            out.append({
                "bin": b, "n": len(idx),
                "mean_predicted": round(sum(scores[i] for i in idx) / len(idx), 4),
                "observed_rate": round(sum(labels[i] for i in idx) / len(idx), 4),
            })
    return out


def prioritized_list(accounts, scores, top_k=300):
    """Sales outreach list: top-k by score, capture vs random baseline."""
    order = sorted(range(len(scores)), key=lambda i: -scores[i])[:top_k]
    total = sum(a["converted"] for a in accounts) or 1
    captured = sum(accounts[i]["converted"] for i in order)
    return {
        "top_k": top_k, "captured_conversions": captured,
        "capture_rate": round(captured / total, 4),
        "random_baseline": round(top_k / len(accounts), 4),
        "account_ids": [accounts[i]["account_id"] for i in order[:10]],
    }


def expected_ltv(monthly_revenue, monthly_retention, months=36,
                 monthly_discount=0.01):
    """Discounted expected revenue: sum_t rev * retention^t / (1+d)^t."""
    return round(sum(
        monthly_revenue * (monthly_retention ** t) / ((1 + monthly_discount) ** t)
        for t in range(months)), 2)


def cohort_ltv(accounts, months=36):
    """Mean expected LTV and retention by signup cohort (account/cohort LTV)."""
    cohorts = {}
    for a in accounts:
        cohorts.setdefault(a["cohort"], []).append(a)
    return [{
        "cohort": c, "n": len(rows),
        "mean_monthly_revenue": round(
            sum(r["monthly_revenue"] for r in rows) / len(rows), 2),
        "mean_monthly_retention": round(
            sum(r["monthly_retention"] for r in rows) / len(rows), 4),
        "mean_ltv": round(sum(expected_ltv(
            r["monthly_revenue"], r["monthly_retention"], months)
            for r in rows) / len(rows), 2),
        "conversion_rate": round(
            sum(r["converted"] for r in rows) / len(rows), 4),
    } for c, rows in sorted(cohorts.items())]


def cac_cap(mean_ltv, ltv_to_cac=3.0):
    """CAC cap implied by a target LTV:CAC ratio (pricing/tiering input)."""
    if ltv_to_cac <= 0:
        raise ValueError("ltv_to_cac must be positive")
    return round(mean_ltv / ltv_to_cac, 2)


def b2b_growth_report(n=3000, seed=42):
    """One-call PQL + MQL + LTV/cohort report on seeded synthetic accounts."""
    accounts = generate_accounts(n=n, seed=seed)
    _, pql_scores, pql_metrics = score_model(accounts, PQL_FEATURES, "converted")
    _, mql_scores, mql_metrics = score_model(
        accounts, MQL_FEATURES, "mql_converted")
    cohorts = cohort_ltv(accounts)
    mean_ltv = round(sum(c["mean_ltv"] * c["n"] for c in cohorts)
                     / sum(c["n"] for c in cohorts), 2)
    return {
        "n_accounts": len(accounts),
        "pql": {**pql_metrics,
                "calibration": calibration(
                    [a["converted"] for a in accounts], pql_scores),
                "prioritized": prioritized_list(accounts, pql_scores)},
        "mql": {**mql_metrics,
                "calibration": calibration(
                    [a["mql_converted"] for a in accounts], mql_scores)},
        "mean_ltv_36m": mean_ltv,
        "cac_cap_at_3_to_1": cac_cap(mean_ltv),
        "cohorts": cohorts,
    }
