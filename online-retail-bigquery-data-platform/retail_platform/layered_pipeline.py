"""Raw -> Refined -> Data Product layered pipeline (Wawa update).

Synthetic convenience-store sales records move through three layers with
data-quality rules, quarantine, PII masking, and an ops triage summary.
Standard library only; no real retailer data.
"""
from dataclasses import dataclass, field
import hashlib

@dataclass
class LayerResult:
    raw: list = field(default_factory=list)
    refined: list = field(default_factory=list)
    product: list = field(default_factory=list)
    quarantine: list = field(default_factory=list)
    alerts: list = field(default_factory=list)

def mask(value):
    return hashlib.sha256(str(value).encode()).hexdigest()[:12] if value else None

def run_layered_pipeline(records):
    result = LayerResult(raw=list(records))
    seen = set()
    for r in records:
        reasons = []
        if r.get("sale_id") in seen: reasons.append("duplicate_sale_id")
        seen.add(r.get("sale_id"))
        if not r.get("store_id"): reasons.append("missing_store")
        if (r.get("quantity") or 0) <= 0: reasons.append("nonpositive_quantity")
        if (r.get("amount") or 0) < 0: reasons.append("negative_amount")
        if reasons:
            result.quarantine.append({**r, "reasons": reasons})
            continue
        result.refined.append({
            "sale_id": r["sale_id"], "store_id": r["store_id"],
            "product": str(r.get("product", "")).strip().lower(),
            "quantity": int(r["quantity"]), "amount": round(float(r["amount"]), 2),
            "customer_hash": mask(r.get("customer_id")),
        })
    by_store = {}
    for r in result.refined:
        s = by_store.setdefault(r["store_id"], {"store_id": r["store_id"], "sales": 0, "units": 0, "revenue": 0.0})
        s["sales"] += 1; s["units"] += r["quantity"]; s["revenue"] = round(s["revenue"] + r["amount"], 2)
    result.product = sorted(by_store.values(), key=lambda x: x["store_id"])
    if result.quarantine:
        result.alerts.append(f"quarantined={len(result.quarantine)} review data-quality rules")
    if not result.refined:
        result.alerts.append("no refined rows; check upstream ingestion")
    return result

def triage(result):
    rate = len(result.quarantine) / len(result.raw) if result.raw else 0.0
    return {"raw": len(result.raw), "refined": len(result.refined),
            "quarantine": len(result.quarantine), "quarantine_rate": round(rate, 4),
            "stores": len(result.product), "alerts": result.alerts,
            "verdict": "HOLD" if rate > 0.2 else "PROMOTE"}
