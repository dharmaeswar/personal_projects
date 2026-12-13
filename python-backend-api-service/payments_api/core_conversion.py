"""Core-banking conversion/install planning (synthetic).

Validates source-to-target customer/account field mapping, reconciles
balances, names every break, and gates cutover on an install checklist.
No vendor core system (SilverLake/20/20 or other) is modelled or claimed.
"""
from decimal import Decimal

PRODUCT_CODES = {"CHECKING": "DDA", "SAVINGS": "SAV", "CD": "COD", "LOAN": "LN"}
CHECKLIST = ["mapping-signed-off", "mock-conversion-passed", "balances-reconciled",
             "interfaces-tested", "rollback-plan-ready"]

def plan_conversion(source, target, checklist_done):
    """source/target: lists of dicts. Returns reconciliation report dict."""
    breaks, seen, by_id = [], set(), {}
    for t in target:
        if t["account_id"] in by_id:
            breaks.append(f"duplicate target account {t['account_id']}")
        by_id[t["account_id"]] = t
    for s in source:
        aid = s["account_id"]
        if aid in seen:
            breaks.append(f"duplicate source account {aid}")
        seen.add(aid)
        code = PRODUCT_CODES.get(s["product"])
        if code is None:
            breaks.append(f"unmapped product {s['product']} account {aid}")
            continue
        t = by_id.get(aid)
        if t is None:
            breaks.append(f"missing target account {aid}")
            continue
        if t["customer_id"] != s["customer_id"]:
            breaks.append(f"customer mismatch account {aid}")
        if t["product_code"] != code:
            breaks.append(f"product mismatch account {aid}")
        if Decimal(str(t["balance"])) != Decimal(str(s["balance"])):
            breaks.append(f"balance mismatch account {aid}")
    for t in target:
        if t["account_id"] not in seen:
            breaks.append(f"extra target account {t['account_id']}")
    src_total = sum(Decimal(str(s["balance"])) for s in source)
    tgt_total = sum(Decimal(str(t["balance"])) for t in target)
    blockers = [step for step in CHECKLIST if step not in checklist_done]
    if breaks or src_total != tgt_total:
        blockers.append("conversion-breaks-open")
    return {"source_rows": len(source), "target_rows": len(target),
            "source_total": str(src_total), "target_total": str(tgt_total),
            "breaks": breaks, "reconciled": not breaks and src_total == tgt_total,
            "cutover_blockers": blockers}
