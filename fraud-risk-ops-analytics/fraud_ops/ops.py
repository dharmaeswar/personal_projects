"""Risk Operations performance analytics.

SLA attainment, queue backlog and aging, case throughput, and dispute
rates — the daily ops picture a Fraud & Risk Analyst reports on.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date

from .data import SLA_HOURS, Case

# Backlog aging buckets, in hours since opened, for open (unresolved) cases.
AGING_BUCKETS = ((0, 8), (8, 24), (24, 72), (72, 10**9))
AGING_LABELS = ("0-8h", "8-24h", "24-72h", "72h+")


def sla_attainment(cases: list[Case]) -> dict:
    """Share of resolved cases closed within their queue's SLA target."""
    if not cases:
        return {"cases": 0, "within_sla": 0, "attainment": 0.0}
    within = sum(1 for c in cases if c.hours_to_resolve <= c.sla_hours)
    return {
        "cases": len(cases),
        "within_sla": within,
        "breaches": len(cases) - within,
        "attainment": round(within / len(cases), 4),
    }


def sla_by_queue(cases: list[Case]) -> list[dict]:
    groups: dict[str, list[Case]] = defaultdict(list)
    for c in cases:
        groups[c.queue].append(c)
    rows = []
    for queue, group in sorted(groups.items()):
        att = sla_attainment(group)
        rows.append(
            {
                "queue": queue,
                "sla_hours": SLA_HOURS[queue],
                "cases": att["cases"],
                "attainment": att["attainment"],
                "breaches": att["breaches"],
                "median_hours_to_resolve": round(
                    sorted(c.hours_to_resolve for c in group)[len(group) // 2], 1
                ),
            }
        )
    rows.sort(key=lambda r: r["attainment"])
    return rows


def backlog(cases: list[Case], as_of: date, sla_hours: int = 24) -> dict:
    """Open-case backlog as of a date.

    A case counts as open if its resolution time would carry it past
    ``as_of``; aging is measured from the opened date. This is a
    reporting approximation on synthetic data, stated in the README.
    """
    open_cases = []
    for c in cases:
        # Treat a case as still open at as_of when its SLA clock has not
        # yet run out relative to the as-of date.
        age_hours = (as_of - c.opened).days * 24
        if age_hours < 0:
            continue
        if age_hours < c.hours_to_resolve:
            open_cases.append((c, age_hours))
    buckets = Counter()
    for _, age in open_cases:
        for (lo, hi), label in zip(AGING_BUCKETS, AGING_LABELS):
            if lo <= age < hi:
                buckets[label] += 1
                break
    overdue = sum(1 for c, _ in open_cases if (as_of - c.opened).days * 24 > c.sla_hours)
    return {
        "as_of": as_of.isoformat(),
        "open_cases": len(open_cases),
        "overdue": overdue,
        "aging_buckets": {label: buckets.get(label, 0) for label in AGING_LABELS},
    }


def throughput(cases: list[Case]) -> dict:
    """Cases per day overall and per handler, plus queue mix."""
    if not cases:
        return {"cases_per_day": 0.0, "per_handler_per_day": 0.0, "days": 0}
    days = (max(c.opened for c in cases) - min(c.opened for c in cases)).days + 1
    handlers = len({c.handler for c in cases})
    return {
        "cases": len(cases),
        "days": days,
        "cases_per_day": round(len(cases) / days, 2),
        "handlers": handlers,
        "per_handler_per_day": round(len(cases) / days / handlers, 2),
        "queue_mix": dict(Counter(c.queue for c in cases)),
    }


def dispute_rate(cases: list[Case]) -> dict:
    """Dispute rate overall and by outcome — the customer-challenge picture."""
    if not cases:
        return {"cases": 0, "disputes": 0, "dispute_rate": 0.0, "by_outcome": []}
    disputes = sum(1 for c in cases if c.disputed)
    by_outcome = []
    for outcome in sorted({c.outcome for c in cases}):
        group = [c for c in cases if c.outcome == outcome]
        d = sum(1 for c in group if c.disputed)
        by_outcome.append(
            {
                "outcome": outcome,
                "cases": len(group),
                "disputes": d,
                "dispute_rate": round(d / len(group), 4) if group else 0.0,
            }
        )
    return {
        "cases": len(cases),
        "disputes": disputes,
        "dispute_rate": round(disputes / len(cases), 4),
        "by_outcome": by_outcome,
    }


def ops_summary(cases: list[Case], as_of: date) -> dict:
    return {
        "sla": sla_attainment(cases),
        "sla_by_queue": sla_by_queue(cases),
        "backlog": backlog(cases, as_of),
        "throughput": throughput(cases),
        "disputes": dispute_rate(cases),
    }
