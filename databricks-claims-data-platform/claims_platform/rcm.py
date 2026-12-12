"""Revenue-cycle analytics over synthetic laboratory claims.

Added Dec 12, 2026 for a Labcorp-style RCM Data Analyst I role. The module
works on plain dictionaries so the same checks map onto SQL/SAS extracts:
claim-level validation, lifecycle and payer scorecards, open-inventory aging,
expected-versus-paid reimbursement variance, and a small ANSI X12-style
remittance segment summary. All data is synthetic; no PHI is used and no
real payer, patient, or Labcorp system is modelled.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta

OPEN_STATUSES = {"submitted", "pending", "denied", "appealed"}
CLOSED_STATUSES = {"paid", "closed"}


def _d(value):
    return date.fromisoformat(value) if isinstance(value, str) else value


def validate_claims(claims):
    """Return one issue dict per broken rule; never drop a claim silently."""
    issues, seen = [], set()
    for c in claims:
        cid = c.get("claim_id")
        if cid in seen:
            issues.append({"claim_id": cid, "rule": "duplicate_claim_id"})
        seen.add(cid)
        if not c.get("payer"):
            issues.append({"claim_id": cid, "rule": "missing_payer"})
        if c.get("billed", 0) < 0 or c.get("paid", 0) < 0:
            issues.append({"claim_id": cid, "rule": "negative_amount"})
        if c.get("paid", 0) > c.get("billed", 0):
            issues.append({"claim_id": cid, "rule": "paid_exceeds_billed"})
        if c.get("status") == "denied" and not c.get("denial_reason"):
            issues.append({"claim_id": cid, "rule": "denied_without_reason"})
        if c.get("submitted_date") and c.get("service_date"):
            if _d(c["submitted_date"]) < _d(c["service_date"]):
                issues.append({"claim_id": cid, "rule": "submitted_before_service"})
        if c.get("adjudicated_date") and c.get("submitted_date"):
            if _d(c["adjudicated_date"]) < _d(c["submitted_date"]):
                issues.append({"claim_id": cid, "rule": "adjudicated_before_submitted"})
    return issues


def lifecycle_summary(claims):
    """Counts and money by claim status, order entry to post-adjudication."""
    out = {}
    for status in sorted({c["status"] for c in claims}):
        rows = [c for c in claims if c["status"] == status]
        billed = round(sum(c["billed"] for c in rows), 2)
        paid = round(sum(c["paid"] for c in rows), 2)
        out[status] = {
            "claims": len(rows), "billed": billed, "paid": paid,
            "collection_rate": round(paid / billed, 4) if billed else 0.0,
        }
    return out


def payer_scorecard(claims):
    """Per-payer denial rate, collection rate and average days to adjudicate."""
    by_payer = defaultdict(list)
    for c in claims:
        by_payer[c["payer"]].append(c)
    card = {}
    for payer, rows in sorted(by_payer.items()):
        billed = sum(c["billed"] for c in rows)
        paid = sum(c["paid"] for c in rows)
        denied = sum(1 for c in rows if c["status"] == "denied")
        days = [(_d(c["adjudicated_date"]) - _d(c["submitted_date"])).days
                for c in rows if c.get("adjudicated_date") and c.get("submitted_date")]
        card[payer] = {
            "claims": len(rows),
            "denial_rate": round(denied / len(rows), 4) if rows else 0.0,
            "collection_rate": round(paid / billed, 4) if billed else 0.0,
            "avg_days_to_adjudicate": round(sum(days) / len(days), 1) if days else None,
            "top_denial_reason": Counter(
                c["denial_reason"] for c in rows if c.get("denial_reason")
            ).most_common(1)[0][0] if denied else None,
        }
    return card


def inventory_aging(claims, as_of):
    """Weekly open-inventory report: open claims aged from submission date."""
    as_of = _d(as_of)
    buckets = {"0-30": 0, "31-60": 0, "61-90": 0, "90+": 0}
    open_billed = 0.0
    for c in claims:
        if c["status"] not in OPEN_STATUSES:
            continue
        age = (as_of - _d(c["submitted_date"])).days
        key = "0-30" if age <= 30 else "31-60" if age <= 60 else "61-90" if age <= 90 else "90+"
        buckets[key] += 1
        open_billed += c["billed"]
    return {"as_of": as_of.isoformat(), "buckets": buckets,
            "open_claims": sum(buckets.values()), "open_billed": round(open_billed, 2)}


def reimbursement_variance(claims, tolerance=0.02):
    """Flag paid claims reimbursed below the expected (contracted) amount."""
    flags = []
    for c in claims:
        expected = c.get("expected_paid")
        if expected is None or c["status"] != "paid":
            continue
        shortfall = round(expected - c["paid"], 2)
        if expected and shortfall / expected > tolerance:
            flags.append({"claim_id": c["claim_id"], "payer": c["payer"],
                          "expected": expected, "paid": c["paid"],
                          "shortfall": shortfall,
                          "shortfall_rate": round(shortfall / expected, 4)})
    return sorted(flags, key=lambda f: -f["shortfall"])


def x12_remittance_summary(segments):
    """Summarize synthetic ANSI X12 835-style segments (CLP/SVC/CAS).

    CLP carries claim status and paid amount; CAS carries adjustment reason
    codes. This parses segment text only -- it is not a full X12 translator.
    """
    statuses, paid_total, adjustments = Counter(), 0.0, Counter()
    for seg in segments:
        parts = seg.strip().rstrip("~").split("*")
        if parts[0] == "CLP" and len(parts) >= 5:
            statuses[parts[2]] += 1
            paid_total += float(parts[4] or 0)
        elif parts[0] == "CAS" and len(parts) >= 3:
            adjustments[parts[2]] += 1
    return {"claims": sum(statuses.values()), "status_counts": dict(statuses),
            "paid_total": round(paid_total, 2),
            "adjustment_reasons": dict(adjustments)}


def seeded_claims():
    """Deterministic synthetic lab claims across three payers."""
    rows = []
    payers = ["PayerA", "PayerB", "PayerC"]
    statuses = ["paid", "paid", "denied", "pending", "paid", "appealed"]
    reasons = ["medical_necessity", "missing_auth", "coding"]
    for i in range(36):
        billed = 120.0 + 35.0 * (i % 7)
        status = statuses[i % len(statuses)]
        paid = round(billed * (0.62 if i % 5 == 0 else 0.8), 2) if status == "paid" else 0.0
        service = date(2026, 10, 1) + timedelta(days=i % 28)
        submitted = service + timedelta(days=4 + i % 5)
        rows.append({
            "claim_id": f"CLM-{1000 + i}", "payer": payers[i % 3],
            "status": status, "billed": billed, "paid": paid,
            "expected_paid": round(billed * 0.8, 2),
            "denial_reason": reasons[i % 3] if status in ("denied", "appealed") else None,
            "service_date": service.isoformat(),
            "submitted_date": submitted.isoformat(),
            "adjudicated_date": (submitted + timedelta(days=9 + i % 12)).isoformat()
            if status in ("paid", "denied") else None,
        })
    return rows


def weekly_rcm_report(claims, as_of="2026-12-12"):
    """One recurring deliverable: validation, lifecycle, payers, aging, variance."""
    return {
        "issues": validate_claims(claims),
        "lifecycle": lifecycle_summary(claims),
        "payers": payer_scorecard(claims),
        "inventory": inventory_aging(claims, as_of),
        "underpaid": reimbursement_variance(claims),
    }
