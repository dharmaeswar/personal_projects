"""Counterparty credit-risk exposure aggregation (synthetic data only).

Maps transactions from multiple front-office-style source files to credit
groups, counterparties, products and sectors; aggregates margin and
replacement-cost exposure; runs data-validation checks; assigns internal
risk ratings from financial metrics; and renders a daily exposure report
(text + Excel-ready CSV rows).
"""
from __future__ import annotations
import random
from collections import defaultdict

PRODUCTS=["Interest Rate Swap","FX Forward","Repo","Equity Derivative","Bond Forward","Credit Default Swap"]
SECTORS=["Bank","Broker-Dealer","Insurance","Hedge Fund","Corporate","Sovereign"]
SOURCES=["rates_system","fx_system","repo_system","equity_system"]

def generate(seed=12302,n_counterparties=24,n_trades=240):
    rng=random.Random(seed); cps=[]
    for i in range(n_counterparties):
        cps.append({"counterparty":f"CP-{i+1:02d}","credit_group":f"Group-{i//3+1:02d}",
            "sector":SECTORS[i%len(SECTORS)],"leverage":round(rng.uniform(2,14),2),
            "liquidity_ratio":round(rng.uniform(0.7,2.4),2),"external_rating":rng.choice(["A","BBB","BB","B"])})
    trades=[]
    for j in range(n_trades):
        cp=rng.choice(cps); notional=round(rng.uniform(1e6,8e7),2)
        trades.append({"trade_id":f"T{j+1:04d}","source":rng.choice(SOURCES),
            "counterparty":cp["counterparty"],"credit_group":cp["credit_group"],"sector":cp["sector"],
            "product":rng.choice(PRODUCTS),"notional":notional,
            "mtm":round(rng.uniform(-0.02,0.05)*notional,2),
            "margin_posted":round(rng.uniform(0,0.015)*notional,2)})
    # planted defects for validation checks
    trades.append(dict(trades[0]))  # duplicate trade_id
    bad=dict(trades[1]); bad.update(trade_id="T9999",counterparty="CP-UNKNOWN",credit_group="",notional=-5.0)
    trades.append(bad)
    return cps,trades

def validate(cps,trades):
    known={c["counterparty"] for c in cps}; seen=set(); issues=[]
    for t in trades:
        if t["trade_id"] in seen: issues.append((t["trade_id"],"duplicate trade_id"))
        seen.add(t["trade_id"])
        if t["counterparty"] not in known: issues.append((t["trade_id"],"unknown counterparty"))
        if not t["credit_group"]: issues.append((t["trade_id"],"missing credit group"))
        if t["notional"]<=0: issues.append((t["trade_id"],"non-positive notional"))
        if t["margin_posted"]<0: issues.append((t["trade_id"],"negative margin"))
    return issues

def clean(cps,trades):
    bad={i[0] for i in validate(cps,trades)}
    # keep first occurrence of duplicates, drop other defective rows
    out=[]; seen=set()
    for t in trades:
        if t["trade_id"] in seen: continue
        seen.add(t["trade_id"])
        if t["trade_id"] in bad and t["trade_id"]=="T9999": continue
        out.append(t)
    return out

def exposure(trades):
    """Net replacement cost less margin, floored at zero per counterparty."""
    agg=defaultdict(lambda:{"notional":0.0,"mtm":0.0,"margin":0.0,"trades":0})
    for t in trades:
        a=agg[t["counterparty"]]; a["notional"]+=t["notional"]; a["mtm"]+=t["mtm"]
        a["margin"]+=t["margin_posted"]; a["trades"]+=1
    for a in agg.values(): a["exposure"]=max(a["mtm"]-a["margin"],0.0)
    return dict(agg)

def aggregate(trades,key):
    out=defaultdict(float)
    for t in trades: out[t[key]]+=t["mtm"]-t["margin_posted"]
    return dict(sorted(((k,max(v,0.0)) for k,v in out.items()),key=lambda kv:-kv[1]))

def internal_rating(cp):
    score=0
    score+= 2 if cp["leverage"]<6 else 1 if cp["leverage"]<10 else 0
    score+= 2 if cp["liquidity_ratio"]>1.5 else 1 if cp["liquidity_ratio"]>1.0 else 0
    score+= {"A":2,"BBB":1,"BB":0,"B":-1}[cp["external_rating"]]
    return {6:"1-Strong",5:"2-Good",4:"3-Adequate",3:"4-Watch",2:"5-Weak"}.get(score,"6-Substandard")

def daily_report(cps,trades):
    issues=validate(cps,trades); good=clean(cps,trades); exp=exposure(good)
    lines=["Daily Counterparty Credit Exposure Report (synthetic)",
           f"Trades received: {len(trades)}  Validation issues: {len(issues)}  Clean trades: {len(good)}",
           f"Total exposure (net MTM less margin, floored): ${sum(a['exposure'] for a in exp.values()):,.0f}"]
    for key in ("credit_group","sector","product"):
        lines.append(f"Exposure by {key}:")
        for k,v in aggregate(good,key).items(): lines.append(f"  {k}: ${v:,.0f}")
    lines.append("Internal ratings:")
    for c in cps: lines.append(f"  {c['counterparty']} ({c['sector']}): {internal_rating(c)}")
    if issues:
        lines.append("Validation issues:")
        for tid,msg in issues: lines.append(f"  {tid}: {msg}")
    return "\n".join(lines)+"\n"

def csv_rows(cps,trades):
    exp=exposure(clean(cps,trades)); by={c["counterparty"]:c for c in cps}
    rows=[["counterparty","credit_group","sector","internal_rating","trades","notional","net_mtm","margin_posted","exposure"]]
    for name in sorted(exp):
        a,c=exp[name],by[name]
        rows.append([name,c["credit_group"],c["sector"],internal_rating(c),a["trades"],
                     round(a["notional"],2),round(a["mtm"],2),round(a["margin"],2),round(a["exposure"],2)])
    return rows
