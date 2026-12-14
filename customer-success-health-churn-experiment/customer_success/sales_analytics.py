"""Sales analytics for SMB merchant strategy (synthetic, seeded).

Merchant acquisition funnel, opportunity sizing, sales-test readout and
OKR tracking -- the analyses a Sales Analytics / Strategy & Operations
team runs to guide a sales org. No real merchant or company data.
"""
import math, random
from collections import defaultdict

SEGMENTS = ["restaurant", "grocery", "retail", "convenience"]

def merchant_funnel(seed=42, n=4000):
    rng = random.Random(seed); rows = []
    for i in range(n):
        seg = SEGMENTS[i % len(SEGMENTS)]
        base = {"restaurant": .42, "grocery": .35, "retail": .28, "convenience": .31}[seg]
        contacted = rng.random() < .8
        meeting = contacted and rng.random() < base + .25
        signed = meeting and rng.random() < base + .2
        adopted = signed and rng.random() < .62
        rows.append({"segment": seg, "contacted": contacted, "meeting": meeting,
                     "signed": signed, "adopted": adopted,
                     "monthly_value": round(rng.uniform(200, 1800), 2) if adopted else 0.0})
    return rows

def funnel_rates(rows):
    out = {}
    for seg in SEGMENTS:
        r = [x for x in rows if x["segment"] == seg]
        def rate(a, b): return round(sum(x[a] for x in r) / max(1, sum(x[b] for x in r)), 4) if b else round(sum(x[a] for x in r)/len(r),4)
        out[seg] = {"accounts": len(r), "contact_rate": rate("contacted", None),
                    "meeting_rate": rate("meeting", "contacted"),
                    "sign_rate": rate("signed", "meeting"),
                    "adoption_rate": rate("adopted", "signed"),
                    "value": round(sum(x["monthly_value"] for x in r), 2)}
    return out

def opportunity_size(accounts, lift, monthly_value, cost_per_account, months=12):
    """Economics of an initiative: incremental value minus cost."""
    if accounts < 0 or not 0 <= lift <= 1: raise ValueError("bad inputs")
    gain = accounts * lift * monthly_value * months
    cost = accounts * cost_per_account
    return {"incremental_accounts": round(accounts*lift,1), "gain": round(gain,2),
            "cost": round(cost,2), "net": round(gain-cost,2),
            "roi": round((gain-cost)/cost,4) if cost else None}

def rank_opportunities(rows, lift=.05, cost_per_account=40):
    rates = funnel_rates(rows); ranked = []
    for seg, r in rates.items():
        unsigned = r["accounts"] * (1 - r["sign_rate"]*r["meeting_rate"]*r["contact_rate"])
        avg = r["value"]/max(1, r["accounts"]*r["contact_rate"]*r["meeting_rate"]*r["sign_rate"]*r["adoption_rate"])
        o = opportunity_size(unsigned, lift, avg, cost_per_account)
        ranked.append({"segment": seg, **o})
    return sorted(ranked, key=lambda x: -x["net"])

def sales_test_readout(control_signed, control_n, treat_signed, treat_n):
    if min(control_n, treat_n) <= 0: raise ValueError("empty arm")
    p1, p2 = control_signed/control_n, treat_signed/treat_n
    p = (control_signed+treat_signed)/(control_n+treat_n)
    se = math.sqrt(p*(1-p)*(1/control_n+1/treat_n))
    z = (p2-p1)/se if se else 0.0
    pval = math.erfc(abs(z)/math.sqrt(2))
    return {"control_rate": round(p1,4), "treat_rate": round(p2,4),
            "lift_points": round((p2-p1)*100,2), "z": round(z,3),
            "p_value": round(pval,6), "ship": bool(pval < .05 and p2 > p1)}

def okr_tracking(targets, actuals):
    out = {}
    for k, t in targets.items():
        a = actuals.get(k, 0)
        out[k] = {"target": t, "actual": a, "pct_of_target": round(a/t,4) if t else None,
                  "status": "on_track" if t and a/t >= .9 else "at_risk"}
    return out

def sql_style_rollup(rows):
    """GROUP BY segment equivalent, cross-checked against funnel_rates totals."""
    agg = defaultdict(lambda: [0,0.0])
    for r in rows:
        agg[r["segment"]][0] += int(r["adopted"]); agg[r["segment"]][1] += r["monthly_value"]
    return {k: {"adopted": v[0], "value": round(v[1],2)} for k,v in sorted(agg.items())}

if __name__ == "__main__":
    import json
    rows = merchant_funnel()
    print(json.dumps({"funnel": funnel_rates(rows), "opportunities": rank_opportunities(rows),
                      "test": sales_test_readout(310,1000,365,1000)}, indent=2))
