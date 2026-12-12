"""Strategy & analytics advisor module (added Dec 12, 2026).

Synthetic customer-experience / service-operations analytics for a
Strategy & Analytics Advisor style role: segment trend analysis,
driver disaggregation, an analytical business case (investment vs
savings, NPV/payback under scenarios), SQL reconciliation of the
Python totals, and a ranked storyline. All data is synthetic and
seeded; no real member, client, health-plan or Cigna/Evernorth data.
"""
import math, random, sqlite3
from dataclasses import dataclass

SEGMENTS=("digital_self_service","phone_support","provider_services","pharmacy_support")

@dataclass(frozen=True)
class SegmentMonth:
    segment:str; month:int; interactions:int; resolved_first_contact:int
    avg_handle_minutes:float; satisfaction:float; cost_per_interaction:float

def generate(seed=26015004, months=12):
    rng=random.Random(seed); rows=[]
    base={"digital_self_service":(42000,0.82,4.2,4.4,6.5),
          "phone_support":(28000,0.68,11.5,4.0,18.0),
          "provider_services":(12000,0.74,9.0,4.1,15.0),
          "pharmacy_support":(15000,0.71,8.2,4.2,13.5)}
    growth={"digital_self_service":0.03,"phone_support":-0.01,
            "provider_services":0.01,"pharmacy_support":0.015}
    for seg,(vol,fcr,handle,sat,cost) in base.items():
        for m in range(1,months+1):
            v=int(vol*(1+growth[seg])**(m-1)*rng.uniform(0.98,1.02))
            f=min(0.95,max(0.4,fcr+0.002*m+rng.uniform(-0.01,0.01)))
            rows.append(SegmentMonth(seg,m,v,int(v*f),
                round(handle*rng.uniform(0.97,1.03),2),
                round(min(5.0,sat+rng.uniform(-0.08,0.08)),2),cost))
    return rows

def validate(rows):
    good,exceptions=[],[]
    for r in rows:
        reasons=[]
        if r.interactions<=0: reasons.append("non-positive interactions")
        if r.resolved_first_contact>r.interactions: reasons.append("resolved exceeds interactions")
        if not 1<=r.satisfaction<=5: reasons.append("satisfaction out of range")
        if r.cost_per_interaction<0: reasons.append("negative cost")
        (exceptions if reasons else good).append((r,reasons) if reasons else r)
    return good,exceptions

def segment_summary(rows):
    out={}
    total=sum(r.interactions for r in rows)
    for seg in SEGMENTS:
        rs=[r for r in rows if r.segment==seg]
        if not rs: continue
        first=sum(r.interactions for r in rs if r.month<=6)
        second=sum(r.interactions for r in rs if r.month>6)
        inter=sum(r.interactions for r in rs)
        out[seg]={"share":inter/total,"growth_h2_vs_h1":second/first-1,
          "first_contact_rate":sum(r.resolved_first_contact for r in rs)/inter,
          "avg_satisfaction":sum(r.satisfaction*r.interactions for r in rs)/inter,
          "total_cost":sum(r.interactions*r.cost_per_interaction for r in rs),
          "interactions":inter}
    return out

def driver_decomposition(rows, segment):
    """Log-decompose cost change H1->H2 into volume and unit-cost drivers."""
    rs=[r for r in rows if r.segment==segment]
    def agg(months):
        sel=[r for r in rs if r.month in months]
        vol=sum(r.interactions for r in sel)
        cost=sum(r.interactions*r.cost_per_interaction for r in sel)
        return vol,cost,cost/vol
    v1,c1,u1=agg(range(1,7)); v2,c2,u2=agg(range(7,13))
    total=math.log(c2/c1); volume=math.log(v2/v1); unit=math.log(u2/u1)
    return {"total_log_change":total,"volume_driver":volume,
            "unit_cost_driver":unit,"residual":total-volume-unit}

def business_case(investment=1200000, annual_savings=850000, years=5,
                  discount_rate=0.08, scenarios=None):
    scenarios=scenarios or {"downside":0.7,"base":1.0,"upside":1.25}
    out={}
    for name,mult in scenarios.items():
        cash=[-investment]+[annual_savings*mult]*years
        npv=sum(cf/(1+discount_rate)**t for t,cf in enumerate(cash))
        cum=-investment; payback=None
        for t in range(1,years+1):
            cum+=annual_savings*mult
            if cum>=0 and payback is None:
                payback=t-1+(annual_savings*mult-cum)/(annual_savings*mult)
        out[name]={"npv":npv,"payback_years":payback,
                   "savings_multiple":annual_savings*mult*years/investment}
    return out

def sql_reconcile(rows):
    con=sqlite3.connect(":memory:")
    con.execute("CREATE TABLE seg(segment TEXT, interactions INTEGER, cost REAL)")
    con.executemany("INSERT INTO seg VALUES (?,?,?)",
        [(r.segment,r.interactions,r.interactions*r.cost_per_interaction) for r in rows])
    sql={s:(i,c) for s,i,c in con.execute(
        "SELECT segment,SUM(interactions),SUM(cost) FROM seg GROUP BY segment")}
    py={}
    for r in rows:
        i,c=py.get(r.segment,(0,0.0)); py[r.segment]=(i+r.interactions,c+r.interactions*r.cost_per_interaction)
    gaps={s:abs(sql[s][1]-py[s][1]) for s in py}
    return {"max_cost_gap":max(gaps.values()),"segments":len(py),
            "interaction_match":all(sql[s][0]==py[s][0] for s in py)}

def storyline(rows):
    s=segment_summary(rows); lines=[]
    fastest=max(s,key=lambda k:s[k]["growth_h2_vs_h1"])
    lines.append(f"{fastest} grows fastest (H2 vs H1 {s[fastest]['growth_h2_vs_h1']:+.1%}) "
                 f"at {s[fastest]['share']:.1%} of interactions.")
    weakest=min(s,key=lambda k:s[k]["first_contact_rate"])
    lines.append(f"{weakest} has the lowest first-contact resolution "
                 f"({s[weakest]['first_contact_rate']:.1%}); repeat contacts are the cost lever.")
    costly=max(s,key=lambda k:s[k]["total_cost"])
    lines.append(f"{costly} carries the largest service cost "
                 f"(${s[costly]['total_cost']:,.0f}); shifting volume to digital is the business case.")
    bc=business_case()
    lines.append(f"Digital-shift business case: base NPV ${bc['base']['npv']:,.0f}, "
                 f"payback {bc['base']['payback_years']:.1f} years; downside NPV ${bc['downside']['npv']:,.0f}.")
    return lines

if __name__=="__main__":
    rows,_=validate(generate())
    for line in storyline(rows): print("-",line)
    print(sql_reconcile(rows))
