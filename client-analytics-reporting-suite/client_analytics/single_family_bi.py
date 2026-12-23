"""Single-family mortgage BI over synthetic loans: KPIs, DQ, metric definitions."""
from collections import defaultdict

METRICS = {
 "delinquency_rate": "Share of active loans 30+ days past due at month end.",
 "origination_volume": "Sum of original balance for loans originated in month.",
 "avg_upb": "Mean unpaid principal balance across active loans.",
 "prepay_rate": "Share of beginning active loans prepaid in month.",
}

def validate(loans):
    bad=[]
    seen=set()
    for r in loans:
        if r["loan_id"] in seen: bad.append((r["loan_id"],"duplicate"))
        seen.add(r["loan_id"])
        if r["upb"]<0: bad.append((r["loan_id"],"negative_upb"))
        if r["dpd"] not in (0,30,60,90): bad.append((r["loan_id"],"bad_dpd"))
        if not r.get("state"): bad.append((r["loan_id"],"missing_state"))
    return bad

def kpis(loans):
    active=[r for r in loans if r["status"]=="active"]
    if not active: return {"active":0,"delinquency_rate":0.0,"avg_upb":0.0,"origination_volume":0.0}
    return {"active":len(active),
      "delinquency_rate":round(sum(r["dpd"]>=30 for r in active)/len(active),4),
      "avg_upb":round(sum(r["upb"] for r in active)/len(active),2),
      "origination_volume":round(sum(r["orig_balance"] for r in loans),2)}

def by_state(loans):
    g=defaultdict(list)
    for r in loans:
        if r["status"]=="active": g[r["state"]].append(r)
    return {s:kpis(v) for s,v in sorted(g.items())}

def trend(months):
    """months: list of (label, loans) -> KPI rows with MoM delinquency change."""
    rows=[]; prev=None
    for label,loans in months:
        k=kpis(loans); k["month"]=label
        k["delinq_mom_pp"]=None if prev is None else round((k["delinquency_rate"]-prev)*100,2)
        prev=k["delinquency_rate"]; rows.append(k)
    return rows

def narrative(rows):
    if not rows: return "No data."
    last=rows[-1]
    return (f"{last['month']}: {last['active']} active loans, delinquency "
            f"{last['delinquency_rate']*100:.1f}%, avg UPB ${last['avg_upb']:,.0f}.")
