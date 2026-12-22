"""Deposits analytics: balances, flows, reconciliation, text themes (synthetic)."""
import re
from collections import Counter

def segment_balances(rows):
    out={}
    for r in rows: out[r['segment']]=out.get(r['segment'],0)+r['balance']
    return out
def net_flow(rows): return sum(r['inflow']-r['outflow'] for r in rows)
def reconcile(a,b,tol=0.01): return abs(a-b)<=tol
def attrition_rate(start,end): return 0 if start==0 else (start-end)/start
def growth_rate(old,new): return 0 if old==0 else (new-old)/old
def top_themes(texts,n=3):
    words=[]
    for t in texts: words+=re.findall(r'[a-z]+',t.lower())
    return Counter(w for w in words if len(w)>3).most_common(n)
def dashboard(rows):
    bal=segment_balances(rows)
    return {'total_balance':sum(bal.values()),'segments':bal,'net_flow':net_flow(rows),'accounts':len(rows)}
def governance_check(metric,owner,definition):
    return bool(metric and owner and definition)
