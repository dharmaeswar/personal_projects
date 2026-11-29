"""Validated ingest for cloud billing rows (synthetic AWS-style data)."""

from __future__ import annotations

REQUIRED_FIELDS = ("service", "date", "resource_id", "team")
QUARANTINE_RATE_FLAG = 0.05


def validate_row(row):
    """Return a list of validation errors for one billing row (empty = valid)."""
    if not isinstance(row, dict):
        return ["row is not an object"]
    errors = []
    for field in REQUIRED_FIELDS:
        if not row.get(field):
            errors.append("missing " + field)
    cost = row.get("cost_usd")
    if isinstance(cost, bool) or not isinstance(cost, (int, float)) or cost < 0:
        errors.append("cost_usd must be a non-negative number")
    date = row.get("date", "")
    if not (isinstance(date, str) and len(date) == 10
            and date[4] == "-" and date[7] == "-"):
        errors.append("date must be YYYY-MM-DD")
    return errors


def ingest(rows):
    """Split billing rows into accepted and quarantined (bad rows are never dropped silently).

    Returns a report with the accepted rows, quarantined rows with reasons,
    the quarantine rate, and a flag when the rate crosses the threshold.
    """
    accepted, quarantined = [], []
    for row in rows:
        errors = validate_row(row)
        if errors:
            quarantined.append({"row": row, "reasons": errors})
        else:
            accepted.append(row)
    rate = len(quarantined) / len(rows) if rows else 0.0
    return {
        "accepted": accepted,
        "quarantined": quarantined,
        "accepted_count": len(accepted),
        "quarantined_count": len(quarantined),
        "quarantine_rate": round(rate, 4),
        "flagged": rate > QUARANTINE_RATE_FLAG,
    }


def daily_totals(rows, service=None):
    """Total cost per day, optionally filtered to one service.

    Returns a sorted list of (date, cost_usd) pairs.
    """
    totals = {}
    for row in rows:
        if service is not None and row["service"] != service:
            continue
        totals[row["date"]] = totals.get(row["date"], 0.0) + row["cost_usd"]
    return sorted(totals.items())


def total_cost(rows):
    """Total cost across rows, rounded to cents."""
    return round(sum(row["cost_usd"] for row in rows), 2)
