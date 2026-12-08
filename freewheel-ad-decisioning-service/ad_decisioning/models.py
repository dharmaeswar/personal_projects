"""Data models for the ad decisioning service.

All data is synthetic and seeded. Nothing here describes a real campaign,
advertiser, or audience. Money is in US dollars; bids are CPM (cost per
1,000 impressions), so one served impression costs ``cpm_bid / 1000``.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Creative:
    """One ad creative that a line item can serve."""

    creative_id: str
    name: str
    duration_sec: int
    mime_type: str = "video/mp4"


@dataclass
class LineItem:
    """A buyable line item: one bid, one budget, one targeting set."""

    line_item_id: str
    campaign_id: str
    name: str
    cpm_bid: float
    daily_budget: float
    devices: frozenset = frozenset({"ctv", "mobile", "desktop"})
    genres: frozenset = frozenset({"sports", "news", "drama", "kids"})
    geos: frozenset = frozenset({"US"})
    daypart_start: int = 0
    daypart_end: int = 24
    frequency_cap: int = 3
    creative: Creative | None = None
    spent: float = 0.0

    @property
    def remaining_budget(self) -> float:
        return max(0.0, self.daily_budget - self.spent)


@dataclass(frozen=True)
class AdRequest:
    """One ad opportunity: a viewer, a device, a piece of content."""

    request_id: str
    user_id: str
    device: str
    geo: str
    genre: str
    hour: int
    pod_slots: int = 1


@dataclass(frozen=True)
class Decision:
    """The outcome of one decision: what served, at what price, and why."""

    request_id: str
    line_item_id: str | None
    campaign_id: str | None
    price: float
    reason: str
