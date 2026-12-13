"""Costing master-data checks for the Insight Data Analyst II role.

Synthetic product cost records are validated the way a master-data analyst
would: duplicate SKUs, missing or non-positive costs, stale cost dates,
cost above list price (negative margin), and currency mismatches are
flagged into an escalation queue with a recommended fix per record.
"""
from datetime import date

STALE_DAYS = 180


def validate_cost_records(records, as_of=None):
    """Return (clean, exceptions). Each exception: sku, issue, fix."""
    as_of = as_of or date.today()
    seen, clean, exceptions = set(), [], []
    for r in records:
        sku = (r.get("sku") or "").strip()
        issues = []
        if not sku:
            issues.append(("missing_sku", "Assign a SKU before release"))
        elif sku in seen:
            issues.append(("duplicate_sku", "Merge duplicate master records"))
        seen.add(sku)
        cost, price = r.get("unit_cost"), r.get("list_price")
        if cost is None:
            issues.append(("missing_cost", "Request costing from product team"))
        elif cost <= 0:
            issues.append(("nonpositive_cost", "Correct cost to a positive value"))
        if cost is not None and price is not None and cost > price:
            issues.append(("negative_margin", "Review cost vs list price with pricing"))
        updated = r.get("cost_updated")
        if updated and (as_of - updated).days > STALE_DAYS:
            issues.append(("stale_cost", "Refresh costing; older than 180 days"))
        if r.get("currency") not in (None, "USD"):
            issues.append(("currency_mismatch", "Convert costing to USD master currency"))
        if issues:
            exceptions.extend(
                {"sku": sku or "(blank)", "issue": i, "fix": f} for i, f in issues
            )
        else:
            clean.append(r)
    return clean, exceptions


def margin_summary(clean):
    """Average margin % and count of clean records, spreadsheet-style."""
    margins = [
        (r["list_price"] - r["unit_cost"]) / r["list_price"] * 100
        for r in clean if r.get("list_price")
    ]
    return {
        "records": len(clean),
        "avg_margin_pct": round(sum(margins) / len(margins), 2) if margins else 0.0,
    }


def escalation_queue(exceptions):
    """Group exceptions by issue for the data-steward work queue."""
    queue = {}
    for e in exceptions:
        queue.setdefault(e["issue"], []).append(e["sku"])
    return {k: sorted(v) for k, v in sorted(queue.items())}
