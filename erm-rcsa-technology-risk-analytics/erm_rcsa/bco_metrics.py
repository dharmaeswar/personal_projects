"""BCO Metrics, Analytics & Monitoring (added Dec 11, 2026 for SMBC Associate,
Business Control Office - Metrics, Analytics & Monitoring, 1455978200).

KRI inventory governance (onboard / modify / retire / annual refresh /
rationalization), monthly KRI reporting (completeness and accuracy reviews,
breach monitoring, review-and-challenge queue), control-monitoring routines,
Tableau/Power BI-ready dashboard rows, and deterministic AI-style insights
(z-score anomaly + trend) over synthetic data. Stdlib only.
"""
from __future__ import annotations
import statistics

STATUSES = {"ACTIVE", "RETIRED", "PENDING"}
ACTIONS = {"ONBOARD", "MODIFY", "RETIRE", "REFRESH"}

def govern_inventory(inventory, action, kri_id, **changes):
    """Apply one inventory lifecycle action; returns a new inventory list."""
    if action not in ACTIONS: raise ValueError(f"unknown action {action}")
    inv=[dict(k) for k in inventory]; by={k["kri_id"]:k for k in inv}
    if action=="ONBOARD":
        if kri_id in by: raise ValueError("duplicate kri_id")
        for f in ("name","owner","warning","breach"):
            if f not in changes: raise ValueError(f"missing {f}")
        inv.append({"kri_id":kri_id,"status":"ACTIVE","months_since_refresh":0,**changes})
    else:
        if kri_id not in by: raise ValueError("unknown kri_id")
        k=by[kri_id]
        if action=="RETIRE": k["status"]="RETIRED"
        elif action=="REFRESH": k["months_since_refresh"]=0; k.update(changes)
        else: k.update(changes)  # MODIFY thresholds/owner/methodology
    return inv

def rationalization_candidates(inventory, stale_months=12):
    """Active KRIs due annual refresh, plus duplicate-name KRIs to rationalize."""
    active=[k for k in inventory if k["status"]=="ACTIVE"]
    stale=[k["kri_id"] for k in active if k.get("months_since_refresh",0)>=stale_months]
    names={}
    for k in active: names.setdefault(k["name"].lower(),[]).append(k["kri_id"])
    dupes=[ids for ids in names.values() if len(ids)>1]
    return {"stale_refresh":stale,"duplicate_names":dupes}

def monthly_reporting(inventory, submissions):
    """Completeness/accuracy review + breach monitoring for one month.
    submissions: {kri_id: {"value": float|None, "source_total": float|None}}"""
    active=[k for k in inventory if k["status"]=="ACTIVE"]
    missing, inaccurate, breaches, warnings, rows = [],[],[],[],[]
    for k in active:
        s=submissions.get(k["kri_id"]) or {}
        v=s.get("value")
        if v is None: missing.append(k["kri_id"]); status="MISSING"
        else:
            if s.get("source_total") is not None and abs(v-s["source_total"])>1e-9:
                inaccurate.append(k["kri_id"])
            hi=k.get("higher_is_worse",True)
            if (v>=k["breach"]) if hi else (v<=k["breach"]): status="BREACH"; breaches.append(k["kri_id"])
            elif (v>=k["warning"]) if hi else (v<=k["warning"]): status="WARNING"; warnings.append(k["kri_id"])
            else: status="OK"
        rows.append({"kri_id":k["kri_id"],"name":k["name"],"owner":k.get("owner",""),
                     "value":v,"warning":k["warning"],"breach":k["breach"],"status":status})
    n=len(active)
    return {"rows":rows,"missing":missing,"inaccurate":inaccurate,"breaches":breaches,
            "warnings":warnings,"completeness_pct":round(100*(n-len(missing))/n,1) if n else 100.0,
            "challenge_queue":sorted(set(missing+inaccurate+breaches))}

def ai_insights(history_by_kri, z_threshold=2.0):
    """Deterministic anomaly/trend insights (no LLM): latest reading vs history."""
    out=[]
    for kri_id, hist in sorted(history_by_kri.items()):
        if len(hist)<4: continue
        prior, latest = hist[:-1], hist[-1]
        sd=statistics.pstdev(prior) or 0.0
        z=(latest-statistics.mean(prior))/sd if sd else (float("inf") if latest!=statistics.mean(prior) else 0.0)
        trend="worsening" if hist[-1]>hist[-2]>hist[-3] else ("improving" if hist[-1]<hist[-2]<hist[-3] else "stable")
        if abs(z)>=z_threshold or trend=="worsening":
            out.append({"kri_id":kri_id,"latest":latest,"z_score":(999.0 if z==float("inf") else round(z,2)),"trend":trend,
                        "insight":f"{kri_id}: latest {latest} is {abs(z):.1f} sigma from history; trend {trend} - review control effectiveness."})
    return out

def dashboard_rows(report, insights):
    """Tableau / Power BI-ready flat rows joining status with AI insight text."""
    ins={i["kri_id"]:i["insight"] for i in insights}
    return [{**r,"ai_insight":ins.get(r["kri_id"],"")} for r in report["rows"]]
