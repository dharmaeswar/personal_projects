"""Retail store sales pipeline: bronze->silver->gold with quarantine + reconciliation."""
from collections import defaultdict

def validate_sales(rows):
    clean, quarantine = [], []
    seen=set()
    for r in rows:
        reasons=[]
        if r["sale_id"] in seen: reasons.append("duplicate_sale_id")
        seen.add(r["sale_id"])
        if not r.get("store_id"): reasons.append("missing_store")
        if r.get("quantity",0) <= 0: reasons.append("bad_quantity")
        if r.get("unit_price",-1) < 0: reasons.append("bad_price")
        if abs(r.get("total",0) - r.get("quantity",0)*r.get("unit_price",0)) > 0.01: reasons.append("total_mismatch")
        (quarantine if reasons else clean).append({**r, "reasons": reasons} if reasons else r)
    return clean, quarantine

def gold_daily_store(clean):
    agg=defaultdict(lambda: {"revenue":0.0,"units":0,"sales":0})
    for r in clean:
        k=(r["date"], r["store_id"])
        agg[k]["revenue"]+=r["total"]; agg[k]["units"]+=r["quantity"]; agg[k]["sales"]+=1
    return [{"date":d,"store_id":s,**{**v,"revenue":round(v["revenue"],2)}} for (d,s),v in sorted(agg.items())]

def reconcile(clean, gold):
    silver=round(sum(r["total"] for r in clean),2)
    gold_total=round(sum(g["revenue"] for g in gold),2)
    return {"silver_revenue":silver,"gold_revenue":gold_total,"match":abs(silver-gold_total)<=0.01}

def governed_query(gold, store_id=None):
    """Natural-language-analytics style governed view: only gold aggregates, optional store filter."""
    rows=[g for g in gold if store_id is None or g["store_id"]==store_id]
    return {"rows":rows,"total_revenue":round(sum(r["revenue"] for r in rows),2)}
