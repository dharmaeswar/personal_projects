"""Synthetic multi-asset portfolio / manager analysis for endowment-style research.
Deterministic, stdlib only. No real manager or market data."""
import math, statistics
ASSETS=["Global Equities","Fixed Income","Hedge Funds","Private Equity","Venture Capital","Real Assets"]
def seeded_managers():
    rows=[]
    for i,a in enumerate(ASSETS):
        for j in range(3):
            rets=[round(0.02+0.01*math.sin(i+j+k)+0.005*((k%3)-1),6) for k in range(12)]
            rows.append({"manager":f"{a} Manager {j+1}","asset":a,"weight":round(1/18,6),"returns":rets,"benchmark":[round(r-0.002*(1 if j==0 else -0.5),6) for r in rets]})
    return rows
def manager_stats(m):
    r=m["returns"]; b=m["benchmark"]; excess=[x-y for x,y in zip(r,b)]
    vol=statistics.pstdev(r)*math.sqrt(4) if len(r)>1 else 0
    te=statistics.pstdev(excess)*math.sqrt(4) if len(excess)>1 else 0
    return {"manager":m["manager"],"asset":m["asset"],"ann_return":round(statistics.mean(r)*4,6),"volatility":round(vol,6),"excess_ann":round(statistics.mean(excess)*4,6),"tracking_error":round(te,6),"info_ratio":round((statistics.mean(excess)*4/te),4) if te else 0.0}
def asset_exposures(managers):
    out={}
    for m in managers: out[m["asset"]]=round(out.get(m["asset"],0)+m["weight"],6)
    return out
def contribution(managers):
    return sorted(({"manager":m["manager"],"asset":m["asset"],"contribution":round(m["weight"]*statistics.mean(m["returns"])*4,6)} for m in managers),key=lambda x:-x["contribution"])
def due_diligence_flags(managers):
    flags=[]
    for m in managers:
        s=manager_stats(m)
        if s["excess_ann"]<0: flags.append({"manager":m["manager"],"flag":"negative excess return","value":s["excess_ann"]})
        if s["volatility"]>0.08: flags.append({"manager":m["manager"],"flag":"high volatility","value":s["volatility"]})
    return flags
def portfolio_report(managers=None):
    managers=managers or seeded_managers()
    stats=[manager_stats(m) for m in managers]
    return {"managers":len(managers),"assets":asset_exposures(managers),"top_contributors":contribution(managers)[:5],"flags":due_diligence_flags(managers),"best_info_ratio":max(stats,key=lambda x:x["info_ratio"])}
