"""Synthetic payments transaction ETL: analysis/design/programming/debugging support.

Validates transaction extracts, quarantines bad rows with reasons, loads an
idempotent daily mart, reconciles source-to-mart totals, and emits install/
maintenance runbook steps. Synthetic data only; no real Visa data claimed.
"""
from collections import defaultdict

REQUIRED = ("txn_id", "merchant_id", "amount_cents", "currency", "status", "txn_date")
STATUSES = {"approved", "declined", "reversed"}

def validate(rows):
    clean, quarantine, seen = [], [], set()
    for r in rows:
        reasons = []
        for f in REQUIRED:
            if r.get(f) in (None, ""):
                reasons.append(f"missing:{f}")
        if r.get("txn_id") in seen:
            reasons.append("duplicate:txn_id")
        seen.add(r.get("txn_id"))
        if isinstance(r.get("amount_cents"), (int, float)) and r["amount_cents"] < 0:
            reasons.append("negative:amount_cents")
        if r.get("status") not in STATUSES:
            reasons.append("bad:status")
        (quarantine if reasons else clean).append({**r, "reasons": reasons} if reasons else r)
    return clean, quarantine

def load_mart(clean):
    mart = {}
    for r in clean:  # idempotent by txn_id: reload overwrites same key
        mart[r["txn_id"]] = r
    daily = defaultdict(lambda: {"txns": 0, "approved_cents": 0, "declined": 0})
    for r in mart.values():
        d = daily[(r["txn_date"], r["currency"])]
        d["txns"] += 1
        if r["status"] == "approved":
            d["approved_cents"] += r["amount_cents"]
        if r["status"] == "declined":
            d["declined"] += 1
    return mart, dict(daily)

def reconcile(rows, mart):
    src_ids = {r.get("txn_id") for r in rows if r.get("txn_id")}
    return {"source_ids": len(src_ids), "mart_ids": len(mart),
            "missing_in_mart": sorted(src_ids - set(mart)),
            "approval_rate": round(sum(1 for r in mart.values() if r["status"]=="approved")/len(mart),4) if mart else 0.0}

def runbook():
    return ["1. Validate extract contract", "2. Quarantine bad rows with reasons",
            "3. Idempotent mart load by txn_id", "4. Reconcile source-to-mart",
            "5. Publish daily approval metrics", "6. Alert on quarantine spike"]
