"""Supply-planning KPI layer: OTIF, backlog, inventory accuracy, alerts.

Added Dec 10, 2026 for the BD (Becton Dickinson) Data Analyst, Supply Chain
Planning role (Franklin Lakes, NJ; posting 104369431312). The JD centres on
inventory management, product allocation/escalation, monthly KPI performance,
backlog and inventory-accuracy metrics, OTIF root-cause analytics, executive
and operational dashboards, data-cleansing alerts, and automating manual
Excel reporting. This module computes those KPIs from order / inventory
records with plain standard-library code so every number is auditable.

Synthetic/demo data only; no SAP/ERP connection and no real BD data.
"""
from __future__ import annotations
from collections import Counter
from dataclasses import dataclass

@dataclass(frozen=True)
class Order:
    order_id: str; sku: str; region: str; qty_ordered: int; qty_shipped: int
    promised_day: int; shipped_day: int | None  # None = still in backlog
    allocated: bool = True

@dataclass(frozen=True)
class StockCount:
    sku: str; region: str; system_qty: int; counted_qty: int

def otif(orders):
    """On-time-in-full: shipped by promised day AND full quantity."""
    shipped=[o for o in orders if o.shipped_day is not None]
    if not shipped: return {"orders":0,"otif_rate":0.0,"on_time_rate":0.0,"in_full_rate":0.0,"miss_reasons":{}}
    on_time=sum(o.shipped_day<=o.promised_day for o in shipped)
    in_full=sum(o.qty_shipped>=o.qty_ordered for o in shipped)
    both=sum(o.shipped_day<=o.promised_day and o.qty_shipped>=o.qty_ordered for o in shipped)
    reasons=Counter()
    for o in shipped:
        if o.shipped_day>o.promised_day and o.qty_shipped<o.qty_ordered: reasons["late_and_short"]+=1
        elif o.shipped_day>o.promised_day: reasons["late"]+=1
        elif o.qty_shipped<o.qty_ordered: reasons["short"]+=1
    n=len(shipped)
    return {"orders":n,"otif_rate":both/n,"on_time_rate":on_time/n,"in_full_rate":in_full/n,"miss_reasons":dict(reasons)}

def backlog(orders, today, aging_buckets=(7,14,30)):
    open_o=[o for o in orders if o.shipped_day is None]
    buckets=Counter(); units=0
    for o in open_o:
        age=today-o.promised_day; units+=max(o.qty_ordered-o.qty_shipped,0)
        label="not_due" if age<0 else next((f"<={b}d" for b in aging_buckets if age<=b), f">{aging_buckets[-1]}d")
        buckets[label]+=1
    return {"open_orders":len(open_o),"backlog_units":units,"aging":dict(buckets)}

def inventory_accuracy(counts, tolerance=0):
    if not counts: return {"skus":0,"accuracy_rate":0.0,"mean_abs_variance":0.0,"worst":[]}
    exact=sum(abs(c.system_qty-c.counted_qty)<=tolerance for c in counts)
    var=[abs(c.system_qty-c.counted_qty) for c in counts]
    worst=sorted(counts,key=lambda c:abs(c.system_qty-c.counted_qty),reverse=True)[:5]
    return {"skus":len(counts),"accuracy_rate":exact/len(counts),"mean_abs_variance":sum(var)/len(var),
            "worst":[{"sku":c.sku,"region":c.region,"variance":c.counted_qty-c.system_qty} for c in worst]}

def allocation_escalations(orders, today, due_within_days=3):
    """Unallocated or short orders due soon -> escalation queue, worst first."""
    esc=[]
    for o in orders:
        if o.shipped_day is not None: continue
        days=o.promised_day-today; short=o.qty_ordered-o.qty_shipped
        if short>0 and days<=due_within_days:
            esc.append({"order_id":o.order_id,"sku":o.sku,"region":o.region,"short_units":short,
                        "days_to_promise":days,"reason":"unallocated" if not o.allocated else "short_allocation"})
    return sorted(esc,key=lambda e:(e["days_to_promise"],-e["short_units"]))

def data_cleansing_alerts(orders, counts):
    alerts=[]
    seen=set()
    for o in orders:
        if o.order_id in seen: alerts.append(f"duplicate order_id {o.order_id}")
        seen.add(o.order_id)
        if o.qty_ordered<=0: alerts.append(f"{o.order_id}: non-positive qty_ordered")
        if o.qty_shipped<0 or o.qty_shipped>o.qty_ordered: alerts.append(f"{o.order_id}: shipped qty out of range")
        if not o.sku or not o.region: alerts.append(f"{o.order_id}: missing sku/region")
    for c in counts:
        if c.system_qty<0 or c.counted_qty<0: alerts.append(f"{c.sku}/{c.region}: negative stock qty")
    return alerts

def kpi_dashboard(orders, counts, today):
    """One dict an executive/operational dashboard (e.g. Power BI) would read."""
    return {"otif":otif(orders),"backlog":backlog(orders,today),
            "inventory_accuracy":inventory_accuracy(counts),
            "escalations":allocation_escalations(orders,today),
            "data_alerts":data_cleansing_alerts(orders,counts)}
