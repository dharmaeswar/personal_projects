"""Quant analytics for customer engagement (synthetic, seeded).

Customer transaction/behaviour EDA, segmentation, propensity scoring,
matched-pair and A/B campaign readouts, KPI framework -- the analyses a
Quant Analytics team runs on large financial/customer datasets.
No real customer, bank or company data.
"""
import math, random
from collections import defaultdict

SEGMENTS = ["mass", "affluent", "small_business", "student"]

def customer_panel(seed=42, n=6000):
    """Synthetic customers: transactions, balance, digital use, campaign."""
    rng = random.Random(seed); rows = []
    for i in range(n):
        seg = SEGMENTS[i % len(SEGMENTS)]
        base = {"mass": .30, "affluent": .45, "small_business": .40, "student": .22}[seg]
        txns = max(0, int(rng.gauss(28 if seg != "student" else 16, 9)))
        balance = round(max(0.0, rng.gauss({"mass": 4200, "affluent": 38000,
            "small_business": 26000, "student": 900}[seg], 3000)), 2)
        digital = round(min(1.0, max(0.0, rng.gauss(.55, .22))), 4)
        treated = rng.random() < .5
        # planted campaign lift +6 points on engagement for treated
        p_engage = base + .25 * digital + (.06 if treated else 0.0)
        engaged = rng.random() < min(.95, p_engage)
        rows.append({"customer_id": i, "segment": seg, "txns": txns,
                     "balance": balance, "digital_share": digital,
                     "treated": treated, "engaged": engaged,
                     "revenue": round(balance * .012 + txns * 1.7, 2)})
    return rows

def clean_panel(rows):
    """ETL quality gate: reject bad rows with a reason, never silently."""
    clean, rejected = [], []
    seen = set()
    for r in rows:
        if r["customer_id"] in seen: rejected.append((r, "duplicate_id")); continue
        if r["txns"] < 0 or r["balance"] < 0: rejected.append((r, "negative_value")); continue
        if not 0 <= r["digital_share"] <= 1: rejected.append((r, "digital_out_of_range")); continue
        seen.add(r["customer_id"]); clean.append(r)
    return clean, rejected

def segment_kpis(rows):
    """KPI framework by segment: engagement, revenue/customer, digital."""
    out = {}
    for seg in SEGMENTS:
        r = [x for x in rows if x["segment"] == seg]
        if not r: continue
        out[seg] = {"customers": len(r),
            "engagement_rate": round(sum(x["engaged"] for x in r) / len(r), 4),
            "revenue_per_customer": round(sum(x["revenue"] for x in r) / len(r), 2),
            "avg_txns": round(sum(x["txns"] for x in r) / len(r), 2),
            "digital_share": round(sum(x["digital_share"] for x in r) / len(r), 4)}
    return out

def propensity_scores(rows):
    """Logistic-style propensity from txns/digital/balance (standardised)."""
    def stats(key):
        vals = [x[key] for x in rows]; m = sum(vals) / len(vals)
        sd = math.sqrt(sum((v - m) ** 2 for v in vals) / len(vals)) or 1.0
        return m, sd
    mt, st = stats("txns"); md, sd_ = stats("digital_share")
    scored = []
    for r in rows:
        z = -0.4 + 0.55 * (r["txns"] - mt) / st + 0.85 * (r["digital_share"] - md) / sd_
        scored.append({**r, "propensity": round(1 / (1 + math.exp(-z)), 4)})
    return scored

def propensity_deciles(scored):
    """Calibration: engagement rate by propensity decile (should rise)."""
    s = sorted(scored, key=lambda x: x["propensity"]); n = len(s); out = []
    for d in range(10):
        chunk = s[d * n // 10:(d + 1) * n // 10]
        out.append(round(sum(x["engaged"] for x in chunk) / max(1, len(chunk)), 4))
    return out

def ab_readout(rows):
    """Two-proportion z-test: treated vs control engagement."""
    t = [x for x in rows if x["treated"]]; c = [x for x in rows if not x["treated"]]
    pt = sum(x["engaged"] for x in t) / len(t); pc = sum(x["engaged"] for x in c) / len(c)
    p = (sum(x["engaged"] for x in rows)) / len(rows)
    se = math.sqrt(p * (1 - p) * (1 / len(t) + 1 / len(c))) or 1e-9
    z = (pt - pc) / se
    pval = math.erfc(abs(z) / math.sqrt(2))
    return {"treated_rate": round(pt, 4), "control_rate": round(pc, 4),
            "lift_points": round((pt - pc) * 100, 2), "z": round(z, 3),
            "p_value": round(pval, 6), "ship": bool(pt > pc and pval < .05)}

def matched_pair_readout(scored):
    """Match treated to nearest-propensity control; paired lift estimate."""
    treated = [x for x in scored if x["treated"]]
    controls = sorted([x for x in scored if not x["treated"]],
                      key=lambda x: x["propensity"])
    diffs = []
    for t in treated:
        best = min(controls, key=lambda x: abs(x["propensity"] - t["propensity"]))
        diffs.append((1 if t["engaged"] else 0) - (1 if best["engaged"] else 0))
    return {"pairs": len(diffs),
            "matched_lift_points": round(100 * sum(diffs) / max(1, len(diffs)), 2)}

def sql_rollup(rows):
    """SQL-style GROUP BY segment, treated -- reconciled to row count."""
    groups = defaultdict(list)
    for r in rows: groups[(r["segment"], r["treated"])].append(r)
    out = {f"{k[0]}|{'treated' if k[1] else 'control'}":
           {"customers": len(v), "engaged": sum(x["engaged"] for x in v)}
           for k, v in sorted(groups.items())}
    assert sum(v["customers"] for v in out.values()) == len(rows)
    return out

def quant_report(seed=42, n=6000):
    rows, rejected = clean_panel(customer_panel(seed, n))
    scored = propensity_scores(rows)
    return {"customers": len(rows), "rejected": len(rejected),
            "segment_kpis": segment_kpis(rows),
            "propensity_deciles": propensity_deciles(scored),
            "ab": ab_readout(rows), "matched": matched_pair_readout(scored),
            "rollup_groups": len(sql_rollup(rows))}

if __name__ == "__main__":
    import json; print(json.dumps(quant_report(), indent=2))
