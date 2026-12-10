"""Internal-audit analytics: audit-scoping risk scores, automated audit
tests (anomaly detection) and continuous-monitoring summaries.

Added for an Internal Audit Data Analyst role: score business units for
audit scoping, run repeatable anomaly tests over transaction extracts
(duplicates, round-dollar, weekend, self-approval, amount outliers),
and roll exceptions into a monitoring dashboard row set. Synthetic
data only; every flag carries its reason for auditor follow-up.
"""
from __future__ import annotations

import statistics
from collections import Counter
from datetime import date


def audit_scope_score(unit):
    """0-100 scoping score: residual risk, control failures, KRI
    breaches, time since last audit and transaction volume."""
    score = (
        unit["residual_risk"] / 25 * 35
        + min(unit["failed_controls"], 5) / 5 * 25
        + min(unit["kri_breaches"], 4) / 4 * 20
        + min(unit["months_since_audit"], 24) / 24 * 10
        + min(unit["txn_volume"], 100_000) / 100_000 * 10
    )
    return round(min(score, 100.0), 1)


def scope_band(score):
    return "High" if score >= 60 else "Medium" if score >= 35 else "Low"


def rank_audit_scope(units):
    """Units ranked highest scoping score first, with band."""
    ranked = [{**u, "scope_score": audit_scope_score(u)} for u in units]
    for r in ranked:
        r["scope_band"] = scope_band(r["scope_score"])
    return sorted(ranked, key=lambda r: -r["scope_score"])


def detect_anomalies(txns):
    """Automated audit tests. Each txn: id, amount, date (ISO),
    requester, approver, vendor. Returns flags with reasons."""
    flags = []
    seen = Counter((t["vendor"], t["amount"], t["date"]) for t in txns)
    amounts = [t["amount"] for t in txns]
    med = statistics.median(amounts) if amounts else 0
    mad = (statistics.median([abs(a - med) for a in amounts])
           if amounts else 1.0) or 1.0
    for t in txns:
        reasons = []
        if seen[(t["vendor"], t["amount"], t["date"])] > 1:
            reasons.append("possible duplicate posting")
        if t["amount"] >= 5000 and t["amount"] % 1000 == 0:
            reasons.append("round-dollar amount")
        if date.fromisoformat(t["date"]).weekday() >= 5:
            reasons.append("weekend posting")
        if t["requester"] == t["approver"]:
            reasons.append("self-approved (segregation-of-duties break)")
        if 0.6745 * abs(t["amount"] - med) / mad > 3.5:
            reasons.append("amount outlier vs median/MAD")
        if reasons:
            flags.append({"txn_id": t["id"], "amount": t["amount"],
                          "reasons": reasons})
    return flags


def continuous_monitoring(txns):
    """Dashboard summary: coverage, exception rate, flags by test."""
    flags = detect_anomalies(txns)
    by_test = Counter(r for f in flags for r in f["reasons"])
    total = len(txns)
    return {
        "transactions_tested": total,
        "exceptions": len(flags),
        "exception_rate_pct": round(100 * len(flags) / total, 2) if total else 0.0,
        "flags_by_test": dict(sorted(by_test.items())),
        "flagged_value": round(sum(f["amount"] for f in flags), 2),
    }
