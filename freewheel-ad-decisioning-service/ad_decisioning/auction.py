"""Auction: pick the best eligible line item for a request.

The winner is the eligible line item with the highest effective bid:
``cpm_bid * pacing_factor``. Ties break on the lowest line item id, so
the same request against the same state always picks the same winner.
"""

from __future__ import annotations

from .models import AdRequest, LineItem
from .pacing import pacing_factor
from .targeting import is_eligible


def effective_bid(line_item: LineItem, elapsed_fraction: float) -> float:
    """Bid after pacing; 0 when the line item cannot spend any more."""
    return line_item.cpm_bid * pacing_factor(
        line_item.spent, line_item.daily_budget, elapsed_fraction
    )


def select_winner(
    request: AdRequest,
    line_items: list[LineItem],
    impressions: dict[str, dict[str, int]] | None = None,
    elapsed_fraction: float = 0.5,
) -> tuple[LineItem | None, dict[str, str]]:
    """Return (winner, rejections). ``rejections`` maps line item id -> reason."""
    rejections: dict[str, str] = {}
    best: LineItem | None = None
    best_bid = 0.0
    for item in line_items:
        ok, reason = is_eligible(item, request, impressions)
        if not ok:
            rejections[item.line_item_id] = reason
            continue
        bid = effective_bid(item, elapsed_fraction)
        if bid <= 0:
            rejections[item.line_item_id] = "bid_zero_after_pacing"
            continue
        if best is None or bid > best_bid or (
            bid == best_bid and item.line_item_id < best.line_item_id
        ):
            best, best_bid = item, bid
    return best, rejections
