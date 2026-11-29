"""Exception monitoring: detect, rank and age policy exceptions.

An exception is any account (or portfolio slice) outside the written
policy. Each exception carries a severity, an owner, and an age so the
governance cadence can tell what is new, what is stale, and what has
breached its 30-day clearance SLA.
"""
from .policy import POLICY


def detect_exceptions(accounts, policy=None):
    """Scan live accounts against the policy and return the exception register."""
    policy = policy or POLICY
    exceptions = []
    for a in accounts:
        if a["charged_off"]:
            continue
        utilisation = a["balance"] / a["credit_limit"] if a["credit_limit"] else 0.0
        if a["balance"] > a["credit_limit"]:
            exceptions.append(_exc(a, "OVER_LIMIT", "High",
                                   f"balance ${a['balance']:,.0f} exceeds limit ${a['credit_limit']:,.0f}"))
        elif utilisation >= policy["max_utilisation"]:
            exceptions.append(_exc(a, "HIGH_UTILISATION", "Medium",
                                   f"utilisation {utilisation:.0%} at or above {policy['max_utilisation']:.0%} limit"))
        if a["days_past_due"] >= 90:
            exceptions.append(_exc(a, "DELINQUENT_90_PLUS", "High",
                                   f"{a['days_past_due']} days past due — charge-off watch"))
        elif a["days_past_due"] >= 30:
            exceptions.append(_exc(a, "DELINQUENT_30_PLUS", "Medium",
                                   f"{a['days_past_due']} days past due"))
        if a["rating"] == "D" and a["days_past_due"] > 0:
            exceptions.append(_exc(a, "WEAK_RATING_DELINQUENT", "High",
                                   "weakest rating D and past due"))
        if a["last_review_days_ago"] > policy["review_cadence_days"]:
            exceptions.append(_exc(a, "STALE_REVIEW", "Medium",
                                   f"last review {a['last_review_days_ago']} days ago, cadence is "
                                   f"{policy['review_cadence_days']} days"))
    severity_rank = {"High": 0, "Medium": 1, "Low": 2}
    exceptions.sort(key=lambda e: (severity_rank[e["severity"]], -e["balance"]))
    return exceptions


def _exc(account, code, severity, detail):
    return {
        "account_id": account["account_id"],
        "industry": account["industry"],
        "code": code,
        "severity": severity,
        "balance": account["balance"],
        "detail": detail,
        # Age in days since the exception was opened (seeded from review age).
        "age_days": account["last_review_days_ago"],
        "owner": "Credit Policy",
        "status": "Open",
    }


def sla_breaches(exceptions, policy=None):
    """Exceptions open longer than the clearance SLA — these must escalate."""
    policy = policy or POLICY
    return [e for e in exceptions if e["age_days"] > policy["exception_sla_days"]]


def exception_summary(exceptions):
    """Counts by severity and code for the governance report."""
    by_severity = {}
    by_code = {}
    for e in exceptions:
        by_severity[e["severity"]] = by_severity.get(e["severity"], 0) + 1
        by_code[e["code"]] = by_code.get(e["code"], 0) + 1
    return {"total": len(exceptions), "by_severity": by_severity, "by_code": by_code}
