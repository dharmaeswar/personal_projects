"""CSP cost allocation + spend-visibility (synthetic, local).

Allocates cloud-provider cost lines to teams by usage weight, computes
margin vs billed revenue, and flags budget overruns. Money is integer
minor units; allocation uses largest-remainder so totals reconcile.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class CostLine:
    provider: str
    service: str
    minor: int


def allocate(cost_minor, weights):
    """Split cost_minor across {team: weight}; sums exactly to cost."""
    if cost_minor < 0:
        raise ValueError("cost must be >= 0")
    total = sum(weights.values())
    if total <= 0:
        raise ValueError("weights must sum > 0")
    raw = {t: cost_minor * w / total for t, w in weights.items()}
    base = {t: int(v) for t, v in raw.items()}
    rem = cost_minor - sum(base.values())
    for t in sorted(raw, key=lambda t: raw[t] - base[t], reverse=True)[:rem]:
        base[t] += 1
    return base


def spend_report(lines, weights, billed_minor, budgets):
    """Return per-team allocated cost, margin, and over-budget flags."""
    total_cost = sum(l.minor for l in lines)
    alloc = allocate(total_cost, weights)
    revenue = allocate(billed_minor, weights)
    return {
        t: {
            "cost_minor": alloc[t],
            "revenue_minor": revenue[t],
            "margin_minor": revenue[t] - alloc[t],
            "over_budget": alloc[t] > budgets.get(t, 1 << 62),
        }
        for t in weights
    }
