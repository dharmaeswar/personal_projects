"""Synthetic fulfillment semantic layer + agent-answer evaluation.
No dbt/Snowflake/LLM vendor claimed; models definitions only."""
from collections import defaultdict
METRICS={
 "units_shipped":("sum units","grain: center-day"),
 "on_time_rate":("on_time/orders","grain: center-day"),
 "cost_per_order":("cost/orders","grain: center-day")}
def build_mart(rows):
    bad=[]; agg=defaultdict(lambda:[0,0,0,0.0])
    for r in rows:
        if not r.get("center") or r.get("orders",0)<=0 or r.get("on_time",0)>r.get("orders",0) or r.get("units",0)<0:
            bad.append(r); continue
        a=agg[(r["center"],r["day"])]; a[0]+=r["orders"];a[1]+=r["on_time"];a[2]+=r["units"];a[3]+=r["cost"]
    mart=[{"center":c,"day":d,"orders":o,"units_shipped":u,"on_time_rate":round(t/o,4),"cost_per_order":round(cost/o,2)} for (c,d),(o,t,u,cost) in sorted(agg.items())]
    return mart,bad
def evaluate_answer(mart,center,metric,claimed,tol=0.01):
    if metric not in METRICS: return {"ok":False,"reason":"unknown metric"}
    vals=[r[metric] for r in mart if r["center"]==center]
    if not vals: return {"ok":False,"reason":"no data"}
    actual=sum(vals)/len(vals)
    return {"ok":abs(actual-claimed)<=tol,"actual":round(actual,4),"definition":METRICS[metric][0]}
