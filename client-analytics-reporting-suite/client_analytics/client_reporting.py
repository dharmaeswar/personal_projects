"""Client reporting pack: synthetic portfolio vs benchmark reporting.

Added Dec 15, 2026 for Franklin Templeton Client Reporting Analyst
(869984). Validates account-month rows, computes time-weighted style
monthly portfolio/benchmark returns, excess return, asset-class
contribution, Excel-ready report rows and plain-language commentary.
All data synthetic; no real client, fund or Franklin Templeton data.
Does not use Snowflake, FactSet or Aladdin.
"""
from __future__ import annotations
import csv, io, math
from dataclasses import dataclass

@dataclass(frozen=True)
class Row:
    account: str; month: str; asset_class: str
    beginning_value: float; ending_value: float; flows: float
    benchmark_return: float

def sample_rows():
    raw=[
    ("A1","2026-09","Equity",1000000,1032000,0,0.028),
    ("A1","2026-09","Fixed Income",600000,604800,0,0.006),
    ("A1","2026-10","Equity",1032000,1015000,-10000,-0.014),
    ("A1","2026-10","Fixed Income",604800,610000,5000,0.007),
    ("A2","2026-09","Equity",500000,514000,0,0.028),
    ("A2","2026-09","Multi-Asset",300000,303600,0,0.010),
    ("A2","2026-10","Equity",514000,505000,0,-0.014),
    ("A2","2026-10","Multi-Asset",303600,306000,2000,0.006),
    ("BAD","2026-10","Equity",-5,100,0,0.01),
    ("BAD","2026-10","Equity",1000,None,0,0.01),
    ]
    return [Row(*r) for r in raw]

def validate(rows):
    good=[]; exceptions=[]
    seen=set()
    for r in rows:
        key=(r.account,r.month,r.asset_class)
        if r.beginning_value is None or r.ending_value is None or r.beginning_value<=0:
            exceptions.append((key,"missing or non-positive beginning/ending value")); continue
        if key in seen:
            exceptions.append((key,"duplicate account-month-asset row")); continue
        if not (-0.5 < r.benchmark_return < 0.5):
            exceptions.append((key,"benchmark return outside sanity band")); continue
        seen.add(key); good.append(r)
    return good, exceptions

def row_return(r):
    # Modified-Dietz style: gain over beginning value plus half flows.
    return (r.ending_value-r.beginning_value-r.flows)/(r.beginning_value+0.5*r.flows)

def monthly_report(rows):
    good, exc = validate(rows)
    out={}
    for r in good:
        k=(r.account,r.month); d=out.setdefault(k,{"begin":0,"gain":0,"bench_gain":0,"classes":{}})
        gain=r.ending_value-r.beginning_value-r.flows
        d["begin"]+=r.beginning_value; d["gain"]+=gain
        d["bench_gain"]+=r.beginning_value*r.benchmark_return
        d["classes"][r.asset_class]=d["classes"].get(r.asset_class,0)+gain/r.beginning_value if False else gain
    report=[]
    for (acct,month),d in sorted(out.items()):
        # contribution uses total beginning value as denominator
        contrib={c:round(g/d["begin"],6) for c,g in sorted(d["classes"].items())}
        port=d["gain"]/d["begin"]; bench=d["bench_gain"]/d["begin"]
        report.append({"account":acct,"month":month,"beginning_value":round(d["begin"],2),
          "portfolio_return":round(port,6),"benchmark_return":round(bench,6),
          "excess_return":round(port-bench,6),"contributions":contrib})
    return report, exc

def commentary(report):
    lines=[]
    for r in report:
        verb="outperformed" if r["excess_return"]>=0 else "underperformed"
        top=max(r["contributions"], key=lambda c: abs(r["contributions"][c]))
        lines.append(f"{r['account']} {r['month']}: portfolio {r['portfolio_return']:.2%} vs benchmark "
                     f"{r['benchmark_return']:.2%} ({verb} by {abs(r['excess_return']):.2%}); "
                     f"largest contribution {top} {r['contributions'][top]:.2%}.")
    return lines

def excel_csv(report):
    buf=io.StringIO(); w=csv.writer(buf)
    w.writerow(["account","month","beginning_value","portfolio_return","benchmark_return","excess_return"])
    for r in report:
        w.writerow([r["account"],r["month"],r["beginning_value"],r["portfolio_return"],r["benchmark_return"],r["excess_return"]])
    return buf.getvalue()

def reconcile(report):
    # contributions must sum to portfolio return (rounding tolerance)
    return all(abs(sum(r["contributions"].values())-r["portfolio_return"])<2e-6 for r in report)

if __name__=="__main__":
    rep,exc=monthly_report(sample_rows())
    print("\n".join(commentary(rep))); print("exceptions",len(exc),"reconciled",reconcile(rep))
