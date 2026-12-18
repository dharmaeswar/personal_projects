"""Health-plan competitive intelligence reporting (synthetic data only).

Standardizes external plan filings (CMS-PUF/SERFF-style rows) and internal
membership, then builds reusable comparison metrics: premium vs market
median, benefit richness, membership share, affordability flags.
No real plan, filing, or member data.
"""
from statistics import median


def standardize(rows):
    seen, out, bad = set(), [], []
    for r in rows:
        key = (r.get("plan_id"), r.get("plan_year"), r.get("market"))
        if not all(key) or r.get("premium", 0) <= 0:
            bad.append((r, "missing key or non-positive premium")); continue
        if key in seen:
            bad.append((r, "duplicate plan-year-market")); continue
        seen.add(key)
        out.append({**r, "premium": float(r["premium"]),
                    "deductible": float(r.get("deductible", 0)),
                    "members": int(r.get("members", 0))})
    return out, bad


def compare(plans, own_id):
    by_market = {}
    for p in plans:
        by_market.setdefault((p["market"], p["plan_year"]), []).append(p)
    rows = []
    for (market, year), group in sorted(by_market.items()):
        med = median(p["premium"] for p in group)
        total_members = sum(p["members"] for p in group) or 1
        for p in group:
            rows.append({
                "market": market, "plan_year": year, "plan_id": p["plan_id"],
                "is_own": p["plan_id"] == own_id,
                "premium": p["premium"], "market_median": med,
                "premium_vs_median_pct": round(100 * (p["premium"] / med - 1), 2),
                "member_share_pct": round(100 * p["members"] / total_members, 2),
                "deductible": p["deductible"],
                "affordability_flag": "above_market" if p["premium"] > 1.1 * med
                                      else "competitive"})
    return sorted(rows, key=lambda r: (r["market"], r["premium"]))


def reconcile(rows, trusted_total):
    total = sum(r["member_share_pct"] for r in rows)
    return {"share_total": round(total, 2),
            "ok": abs(total - trusted_total) <= 0.5}
