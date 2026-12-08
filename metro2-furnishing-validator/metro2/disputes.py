"""Metro 2 furnishing validator: e-OSCAR dispute tracking (ACDV / AUD).

Under FCRA furnisher duties a direct or bureau-routed dispute must be
investigated and answered inside 30 days of receipt. This module tracks
each dispute from receipt to closure, flags overdue items, and records
the correction the investigation produced so the furnished file and
the dispute log stay consistent.
"""

from datetime import date, timedelta

RESPONSE_WINDOW_DAYS = 30
DISPUTE_TYPES = {"ACDV", "AUD"}


def due_date(received):
    """FCRA response deadline: 30 days after receipt."""
    return received + timedelta(days=RESPONSE_WINDOW_DAYS)


def new_dispute(dispute_id, dispute_type, account, received, field):
    """Create a dispute record; received is a datetime.date."""
    if dispute_type not in DISPUTE_TYPES:
        raise ValueError(f"unknown dispute type {dispute_type!r}")
    return {
        "dispute_id": dispute_id,
        "type": dispute_type,
        "account": account,
        "received": received,
        "due": due_date(received),
        "field": field,
        "status": "open",
        "correction": "",
    }


def close_dispute(dispute, correction, closed_on):
    """Close a dispute with the correction applied to the furnishing."""
    dispute = dict(dispute)
    dispute["status"] = "closed"
    dispute["correction"] = correction
    dispute["closed_on"] = closed_on
    return dispute


def overdue_disputes(disputes, as_of):
    """Open disputes whose 30-day response deadline has passed."""
    return [d for d in disputes
            if d["status"] == "open" and d["due"] < as_of]


def dispute_summary(disputes, as_of):
    """Counts by status and type, plus the overdue list."""
    open_disputes = [d for d in disputes if d["status"] == "open"]
    closed = [d for d in disputes if d["status"] == "closed"]
    return {
        "total": len(disputes),
        "open": len(open_disputes),
        "closed": len(closed),
        "overdue": len(overdue_disputes(disputes, as_of)),
        "by_type": {t: len([d for d in disputes if d["type"] == t])
                    for t in sorted(DISPUTE_TYPES)},
        "overdue_list": overdue_disputes(disputes, as_of),
    }
