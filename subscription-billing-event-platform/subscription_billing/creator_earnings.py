"""Creator monetization earnings — revenue splits, payouts, analytics.

Models the money side of a live-streaming creator platform (the shape of
Twitch Creator Monetization: Partner / Plus-style programs, subscription
and ad revenue, bits-style tipping, extensions): every monetization event
is split between creator and platform by program tier and revenue source,
accrues to the creator's payable balance, and is paid out once it clears
a threshold and a hold period. Revenue analytics aggregate the same
ledger by source and month so creators can see how income is growing.

Rules that keep the maths explainable:
- Money is integer minor units (cents); splits use Decimal half-up
  rounding and creator_share + platform_share always equals the gross.
- Events are idempotent on event_id: a redelivered subscription, ad, or
  bits event never pays a creator twice.
- Refunds/chargebacks reverse the creator share of the original event
  exactly once and can carry a balance negative (recovered from future
  earnings, never silently forgiven).
- Payouts are idempotent on payout_id, respect a minimum threshold and
  a hold period, and only pay the cleared (non-held) balance.

All data is synthetic and local. This is not a Twitch/Amazon client and
moves no real money.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

SOURCES = ("subscription", "ads", "bits", "extension")

# Creator revenue-share percent by program tier and source. Higher tiers
# (partner, plus) earn a larger subscription split, mirroring how creator
# programs reward sustained engagement.
PROGRAMS: dict[str, dict[str, int]] = {
    "affiliate": {"subscription": 50, "ads": 50, "bits": 80, "extension": 70},
    "partner": {"subscription": 60, "ads": 55, "bits": 80, "extension": 70},
    "plus": {"subscription": 70, "ads": 60, "bits": 85, "extension": 75},
}

# Synthetic eligibility gates (followers, streamed hours in window).
ELIGIBILITY: dict[str, tuple[int, int]] = {
    "affiliate": (50, 8),
    "partner": (1_000, 100),
    "plus": (10_000, 500),
}


def split(gross_minor: int, creator_percent: int) -> tuple[int, int]:
    """Return (creator_share, platform_share); shares sum to gross."""
    creator = int(
        (Decimal(gross_minor) * Decimal(creator_percent) / Decimal(100))
        .quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )
    return creator, gross_minor - creator


@dataclass
class Creator:
    creator_id: str
    program: str = "affiliate"
    followers: int = 0
    streamed_hours: int = 0


@dataclass
class EarningEvent:
    event_id: str
    creator_id: str
    source: str
    gross_minor: int
    creator_share_minor: int
    platform_share_minor: int
    occurred_at: int  # epoch seconds
    reversed: bool = False


@dataclass
class Payout:
    payout_id: str
    creator_id: str
    amount_minor: int
    paid_at: int


@dataclass
class CreatorEarningsService:
    payout_threshold_minor: int = 5_000  # $50.00
    hold_seconds: int = 15 * 24 * 3600
    creators: dict[str, Creator] = field(default_factory=dict)
    events: dict[str, EarningEvent] = field(default_factory=dict)
    payouts: dict[str, Payout] = field(default_factory=dict)
    _paid_out_minor: dict[str, int] = field(default_factory=dict)

    # -- creators / programs -------------------------------------------
    def register_creator(self, creator: Creator) -> Creator:
        if creator.creator_id in self.creators:
            raise ValueError(f"creator already registered: {creator.creator_id}")
        if creator.program not in PROGRAMS:
            raise ValueError(f"unknown program: {creator.program}")
        self.creators[creator.creator_id] = creator
        return creator

    def eligible_program(self, followers: int, streamed_hours: int) -> str | None:
        """Highest program whose gates the creator meets, else None."""
        best = None
        for program in ("affiliate", "partner", "plus"):
            need_followers, need_hours = ELIGIBILITY[program]
            if followers >= need_followers and streamed_hours >= need_hours:
                best = program
        return best

    def promote_if_eligible(self, creator_id: str) -> str:
        creator = self._creator(creator_id)
        best = self.eligible_program(creator.followers, creator.streamed_hours)
        order = list(PROGRAMS)
        if best and order.index(best) > order.index(creator.program):
            creator.program = best
        return creator.program

    # -- earnings --------------------------------------------------------
    def record_event(self, event_id: str, creator_id: str, source: str,
                     gross_minor: int, occurred_at: int) -> EarningEvent:
        """Record one monetization event; replays return the original."""
        if event_id in self.events:
            return self.events[event_id]
        creator = self._creator(creator_id)
        if source not in SOURCES:
            raise ValueError(f"unknown revenue source: {source}")
        if gross_minor <= 0:
            raise ValueError("gross amount must be positive")
        percent = PROGRAMS[creator.program][source]
        creator_share, platform_share = split(gross_minor, percent)
        event = EarningEvent(event_id, creator_id, source, gross_minor,
                             creator_share, platform_share, occurred_at)
        self.events[event_id] = event
        return event

    def reverse_event(self, event_id: str) -> EarningEvent:
        """Refund/chargeback: claw back the creator share exactly once."""
        if event_id not in self.events:
            raise ValueError(f"unknown event: {event_id}")
        event = self.events[event_id]
        event.reversed = True  # repeat reversals stay reversed, no double clawback
        return event

    def balance_minor(self, creator_id: str, *, as_of: int | None = None,
                      cleared_only: bool = False) -> int:
        """Payable balance: earned shares minus reversals minus payouts.

        With cleared_only, events still inside the hold period (relative
        to as_of) do not count yet.
        """
        self._creator(creator_id)
        total = 0
        for event in self.events.values():
            if event.creator_id != creator_id or event.reversed:
                continue
            if cleared_only:
                if as_of is None:
                    raise ValueError("as_of is required for cleared balance")
                if event.occurred_at + self.hold_seconds > as_of:
                    continue
            total += event.creator_share_minor
        return total - self._paid_out_minor.get(creator_id, 0)

    # -- payouts ---------------------------------------------------------
    def run_payout(self, payout_id: str, creator_id: str,
                   now: int) -> Payout | None:
        """Pay the cleared balance if it meets the threshold.

        Idempotent on payout_id; returns None (no payout) when the
        cleared balance is below threshold or still on hold.
        """
        if payout_id in self.payouts:
            return self.payouts[payout_id]
        amount = self.balance_minor(creator_id, as_of=now, cleared_only=True)
        if amount < self.payout_threshold_minor:
            return None
        payout = Payout(payout_id, creator_id, amount, now)
        self.payouts[payout_id] = payout
        self._paid_out_minor[creator_id] = (
            self._paid_out_minor.get(creator_id, 0) + amount
        )
        return payout

    # -- revenue analytics ----------------------------------------------
    def earnings_by_source(self, creator_id: str) -> dict[str, int]:
        """Creator-share totals per revenue source (reversals excluded)."""
        self._creator(creator_id)
        totals = {source: 0 for source in SOURCES}
        for event in self.events.values():
            if event.creator_id == creator_id and not event.reversed:
                totals[event.source] += event.creator_share_minor
        return totals

    def earnings_by_month(self, creator_id: str) -> dict[str, int]:
        """Creator-share totals per UTC month (YYYY-MM), for growth views."""
        import datetime

        self._creator(creator_id)
        totals: dict[str, int] = {}
        for event in self.events.values():
            if event.creator_id != creator_id or event.reversed:
                continue
            month = datetime.datetime.fromtimestamp(
                event.occurred_at, tz=datetime.timezone.utc
            ).strftime("%Y-%m")
            totals[month] = totals.get(month, 0) + event.creator_share_minor
        return dict(sorted(totals.items()))

    def platform_revenue_minor(self) -> int:
        return sum(e.platform_share_minor for e in self.events.values()
                   if not e.reversed)

    def _creator(self, creator_id: str) -> Creator:
        if creator_id not in self.creators:
            raise ValueError(f"unknown creator: {creator_id}")
        return self.creators[creator_id]
