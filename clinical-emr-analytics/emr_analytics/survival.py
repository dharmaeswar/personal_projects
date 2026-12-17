"""Synthetic clinical survival analysis: Kaplan-Meier, median, log-rank."""
import math
from collections import defaultdict

def kaplan_meier(times, events):
    if len(times)!=len(events) or not times: raise ValueError("paired nonempty")
    if any(t<0 for t in times): raise ValueError("negative time")
    rows=sorted(zip(times,events)); surv=1.0; out=[]
    for t in sorted(set(x for x,e in rows if e)):
        at=sum(1 for x,e in rows if x>=t); d=sum(1 for x,e in rows if x==t and e)
        surv*=1-d/at; out.append({"time":t,"at_risk":at,"events":d,"survival":round(surv,6)})
    return out

def median_survival(curve):
    return next((r["time"] for r in curve if r["survival"]<=0.5), None)

def logrank(a_times,a_events,b_times,b_events):
    times=sorted(set([t for t,e in zip(a_times,a_events) if e]+[t for t,e in zip(b_times,b_events) if e]))
    obs=exp=var=0.0
    for t in times:
        na=sum(x>=t for x in a_times); nb=sum(x>=t for x in b_times); n=na+nb
        da=sum(x==t and e for x,e in zip(a_times,a_events)); db=sum(x==t and e for x,e in zip(b_times,b_events)); d=da+db
        if n<=1: continue
        obs+=da; exp+=d*na/n; var+=na*nb*d*(n-d)/(n*n*(n-1))
    z=(obs-exp)/math.sqrt(var) if var else 0.0
    return {"observed_a":obs,"expected_a":round(exp,4),"z":round(z,4),"p_value":round(math.erfc(abs(z)/math.sqrt(2)),6)}

def summarize(groups):
    return {k:{"n":len(v[0]),"events":sum(v[1]),"median":median_survival(kaplan_meier(*v)),"curve":kaplan_meier(*v)} for k,v in groups.items()}
