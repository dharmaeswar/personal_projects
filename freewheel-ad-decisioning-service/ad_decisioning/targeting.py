"""Eligibility: does this line item match this request?

Every check is a pure function of the line item, the request, and the
impression counts seen so far today. A line item that fails any check is
never considered by the auction, so targeting mistakes cannot leak into
a served impression.
"""

from __future__ import annotations

from .models import AdRequest, LineItem


def _in_daypart(line_item: LineItem, hour: int) -> bool:
    """Half-open [start, end) hour window; an overnight window wraps."""
    start, end = line_item.daypart_start, line_item.daypart_end
    if start <= end:
        return start <= hour < end
    return hour >= start or hour < end


def is_eligible(
    line_item: LineItem,
    request: AdRequest,
    impressions: dict[str, dict[str, int]] | None = None,
) -> tuple[bool, str]:
    """Return (eligible, reason). ``impressions`` maps user -> line item -> count."""
    if line_item.remaining_budget <= 0:
        return False, "budget_exhausted"
    if request.device not in line_item.devices:
        return False, "device_mismatch"
    if request.genre not in line_item.genres:
        return False, "genre_mismatch"
    if request.geo not in line_item.geos:
        return False, "geo_mismatch"
    if not _in_daypart(line_item, request.hour):
        return False, "outside_daypart"
    if impressions:
        seen = impressions.get(request.user_id, {}).get(line_item.line_item_id, 0)
        if seen >= line_item.frequency_cap:
            return False, "frequency_cap"
    return True, "eligible"
