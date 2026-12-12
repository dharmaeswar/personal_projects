"""Portfolio data reconciliation across internal/external systems."""
from dataclasses import dataclass

@dataclass
class Position:
    security_id: str
    quantity: float
    price: float
    asset_class: str = "fixed_income"
    @property
    def market_value(self): return self.quantity * self.price

def reconcile(internal, external, qty_tol=1e-6, price_tol=1e-4):
    """Return breaks: missing, quantity, price, stale (zero price)."""
    breaks=[]
    ext={p.security_id:p for p in external}
    seen=set()
    for p in internal:
        seen.add(p.security_id)
        q=ext.get(p.security_id)
        if q is None:
            breaks.append({"security_id":p.security_id,"type":"missing_external","internal_mv":p.market_value}); continue
        if abs(p.quantity-q.quantity)>qty_tol:
            breaks.append({"security_id":p.security_id,"type":"quantity","diff":p.quantity-q.quantity})
        if abs(p.price-q.price)>price_tol:
            breaks.append({"security_id":p.security_id,"type":"price","diff":p.price-q.price})
        if p.price<=0 or q.price<=0:
            breaks.append({"security_id":p.security_id,"type":"stale_price"})
    for sid,q in ext.items():
        if sid not in seen:
            breaks.append({"security_id":sid,"type":"missing_internal","external_mv":q.market_value})
    return breaks

def completeness_report(positions, expected_ids):
    have={p.security_id for p in positions}
    missing=sorted(set(expected_ids)-have)
    return {"expected":len(set(expected_ids)),"received":len(have&set(expected_ids)),
            "missing":missing,"complete":not missing,
            "total_mv":sum(p.market_value for p in positions)}

def asset_class_summary(positions):
    out={}
    for p in positions:
        d=out.setdefault(p.asset_class,{"count":0,"market_value":0.0})
        d["count"]+=1; d["market_value"]+=p.market_value
    total=sum(d["market_value"] for d in out.values()) or 1.0
    for d in out.values(): d["weight"]=d["market_value"]/total
    return out
