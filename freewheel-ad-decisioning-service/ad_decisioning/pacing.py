"""Budget pacing: slow a line item down when it is ahead of schedule.

A line item should spend its daily budget roughly evenly across the day.
If it has spent more than its fair share for the elapsed fraction of the
day, its effective bid is scaled down so cheaper, on-pace items win the
auction instead. If it is on pace or behind, it bids at full strength.
"""

from __future__ import annotations


def pacing_factor(spent: float, daily_budget: float, elapsed_fraction: float) -> float:
    """Scale factor in [0, 1] applied to a line item's bid.

    ``elapsed_fraction`` is the share of the day already gone (0 to 1).
    Returns 0 when the budget is gone, 1 when spend is at or below the
    fair-share amount, and a value between 0.05 and 1 when ahead of pace.
    """
    if daily_budget <= 0:
        return 0.0
    if spent >= daily_budget:
        return 0.0
    elapsed = min(max(elapsed_fraction, 0.0), 1.0)
    fair_share = daily_budget * elapsed
    if spent <= fair_share:
        return 1.0
    if fair_share <= 0:
        return 0.05
    return max(0.05, min(1.0, fair_share / spent))
