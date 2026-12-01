"""Product and system analytics over the payments platform.

Answers the "use SQL and analytics tools to assess product and system
performance" part of the role: volume, success and refund rates, the
money-request funnel, and per-user activity — each function written as
the in-memory equivalent of the PostgreSQL query shown in its docstring
(see schema.sql for the tables those queries run against).

All data is synthetic and in-memory; nothing here connects to a
PostgreSQL server. The queries are written so they translate directly
to SQL: filters first, then GROUP BY, then ORDER BY / LIMIT.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal


def _day(iso_ts: str) -> str:
    return datetime.fromisoformat(iso_ts).date().isoformat()


def payment_volume_by_day(service) -> list[dict]:
    """Daily completed-payment count and gross volume.

    SQL: SELECT DATE(created_at) AS day, COUNT(*), SUM(amount)
         FROM payments WHERE status = 'completed'
         GROUP BY day ORDER BY day;
    """
    totals: dict[str, dict] = {}
    for p in service.payments.values():
        if p.status != "completed":
            continue
        day = _day(p.created_at)
        row = totals.setdefault(day, {"day": day, "payments": 0,
                                      "gross_volume": Decimal("0.00")})
        row["payments"] += 1
        row["gross_volume"] += p.amount
    return [dict(day=r["day"], payments=r["payments"],
                 gross_volume=str(r["gross_volume"]))
            for r in sorted(totals.values(), key=lambda r: r["day"])]


def payment_outcomes(service) -> dict:
    """Success / refund / failure mix across all payments.

    SQL: SELECT status, COUNT(*) FROM payments GROUP BY status;
    Refund rate is refunded / (completed + refunded); a payment that
    failed validation never reaches the payments table, so "failed"
    here means a send that was recorded then failed.
    """
    counts = Counter(p.status for p in service.payments.values())
    total = sum(counts.values())
    settled = counts.get("completed", 0) + counts.get("refunded", 0)
    refund_rate = (counts.get("refunded", 0) / settled) if settled else 0.0
    return {"total_payments": total,
            "by_status": dict(sorted(counts.items())),
            "refund_rate": round(refund_rate, 4)}


def request_funnel(service) -> dict:
    """Money-request funnel: requested -> paid / declined / still pending.

    SQL: SELECT status, COUNT(*) FROM money_requests GROUP BY status;
    """
    counts = Counter(r.status for r in service.requests.values())
    total = sum(counts.values())
    paid = counts.get("paid", 0)
    return {"total_requests": total,
            "by_status": dict(sorted(counts.items())),
            "conversion_rate": round(paid / total, 4) if total else 0.0}


def top_senders(service, limit: int = 5) -> list[dict]:
    """Highest-volume senders by completed gross volume.

    SQL: SELECT sender, COUNT(*), SUM(amount) FROM payments
         WHERE status = 'completed' GROUP BY sender
         ORDER BY SUM(amount) DESC LIMIT :limit;
    """
    totals: dict[str, dict] = defaultdict(
        lambda: {"payments": 0, "gross_volume": Decimal("0.00")})
    for p in service.payments.values():
        if p.status != "completed":
            continue
        totals[p.sender]["payments"] += 1
        totals[p.sender]["gross_volume"] += p.amount
    ranked = sorted(totals.items(),
                    key=lambda kv: kv[1]["gross_volume"], reverse=True)
    return [{"user_id": uid, "payments": v["payments"],
             "gross_volume": str(v["gross_volume"])}
            for uid, v in ranked[:limit]]


def review_flag_rate(service) -> dict:
    """Share of completed payments flagged for compliance review.

    SQL: SELECT COUNT(*) FILTER (WHERE review) * 1.0 / COUNT(*)
         FROM payments WHERE status = 'completed';
    """
    completed = [p for p in service.payments.values()
                 if p.status == "completed"]
    flagged = sum(1 for p in completed if p.review)
    return {"completed_payments": len(completed),
            "flagged_for_review": flagged,
            "flag_rate": round(flagged / len(completed), 4)
            if completed else 0.0}


def product_summary(service) -> dict:
    """One combined snapshot for a product-performance report."""
    return {"volume_by_day": payment_volume_by_day(service),
            "outcomes": payment_outcomes(service),
            "request_funnel": request_funnel(service),
            "top_senders": top_senders(service),
            "review_flags": review_flag_rate(service)}
