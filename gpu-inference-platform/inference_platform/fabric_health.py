"""GPU fabric health checks: link error budgets, congestion pacing, alerts.

Synthetic model only; no real fabric, cluster, or vendor system.
"""
from dataclasses import dataclass

@dataclass
class LinkSample:
    link_id: str
    utilization: float
    error_rate: float
    latency_us: float

def classify_link(s, util_warn=0.85, err_warn=0.001, lat_warn=50.0):
    if not 0 <= s.utilization <= 1: raise ValueError("utilization")
    if s.error_rate < 0 or s.latency_us < 0: raise ValueError("negative")
    issues=[]
    if s.utilization>=util_warn: issues.append("congested")
    if s.error_rate>=err_warn: issues.append("errors")
    if s.latency_us>=lat_warn: issues.append("latency")
    return {"link_id":s.link_id,"healthy":not issues,"issues":issues}

def pacing_rate(utilization, base_gbps=400.0, floor=0.25):
    """Reduce send rate as utilization rises; never below floor fraction."""
    if not 0 <= utilization <= 1: raise ValueError("utilization")
    factor=max(floor, 1.0-utilization)
    return round(base_gbps*factor,3)

def fabric_summary(samples):
    rows=[classify_link(s) for s in samples]
    bad=[r for r in rows if not r["healthy"]]
    return {"links":len(rows),"healthy":len(rows)-len(bad),"unhealthy":len(bad),
            "alert":len(bad)>0,"bad_links":[r["link_id"] for r in bad],
            "max_utilization":max((s.utilization for s in samples),default=0.0)}

def reroute_candidates(samples, limit=3):
    healthy=[s for s in samples if classify_link(s)["healthy"]]
    return [s.link_id for s in sorted(healthy,key=lambda s:(s.utilization,s.latency_us))[:limit]]
