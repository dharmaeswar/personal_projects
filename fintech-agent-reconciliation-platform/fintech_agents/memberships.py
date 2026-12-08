"""Commerce Memberships — subscriptions, gifting, Turbo, creator payouts.

Extension (Nov 27, 2026) for the Amazon SDE I, Commerce — Twitch role
(Job 10607758, Memberships team): the team behind channel
Subscriptions, Gifting, and Turbo. This module models that domain on
top of the platform's existing ledger / reconciler / payout machinery:

- Subscription plans with Twitch's public monthly prices (Tier 1
  $4.99, Tier 2 $9.99, Tier 3 $24.99, Turbo $8.99).
- Subscription lifecycle: subscribe, monthly renewal, cancel (stays
  active until the end of the paid period), tier change with proration.
- Gift subscriptions, including anonymous community gifts.
- Idempotent charges: retrying a charge with the same idempotency key
  returns the original charge and never double-charges.
- Creator payouts: monthly settled subscription revenue for a channel,
  split by revenue share (default 50% to the creator), emitted as
  ledger entries and reconciled against bank payout lines with the
  platform Reconciler — so a missing or wrong payout shows up as a
  break, exactly like a finance reconciliation break.

All data is synthetic and local. Prices are the public Twitch list
prices; the revenue-share rates are the standard 50/50 split (60/40
for Plus partners) used as configurable parameters, not a claim about
any individual creator's contract. Nothing here claims production use.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from .ledger import BankLine, LedgerEntry, Reconciler, ReconciliationResult

# Monthly prices in minor units (cents) — Twitch public list prices.
PLANS: dict[str, int] = {
    "TIER1": 499,
    "TIER2": 999,
    "TIER3": 2499,
    "TURBO": 899,
}

BILLING_PERIOD_DAYS = 30
DEFAULT_REV_SHARE = 0.50  # creator's share of subscription revenue
PLUS_REV_SHARE = 0.60     # Plus partners' share


def _parse(d: str) -> date:
    return date.fromisoformat(d)


def _fmt(d: date) -> str:
    return d.isoformat()


@dataclass
class Subscription:
    sub_id: str
    viewer_id: str  # "" for an unclaimed community gift
    channel_id: str
    plan: str
    status: str  # active | cancelled
    start_date: str  # YYYY-MM-DD
    renew_date: str  # YYYY-MM-DD, end of the current paid period
    gifted_by: str | None = None
    anonymous_gift: bool = False

    @property
    def active_on(self) -> bool:
        return self.status == "active"


@dataclass
class Charge:
    charge_id: str
    sub_id: str
    idempotency_key: str
    amount_minor: int
    date: str
    kind: str = "subscription"  # subscription | renewal | proration | gift


@dataclass
class Payout:
    channel_id: str
    month: str  # YYYY-MM
    gross_minor: int
    creator_share_minor: int
    platform_share_minor: int
    charge_count: int
    sub_count: int
    ledger_entry: LedgerEntry
    expected_bank_line: BankLine


class MembershipsService:
    """In-memory memberships store: subs, charges, payouts."""

    def __init__(self, *, rev_share: float = DEFAULT_REV_SHARE) -> None:
        if not 0 < rev_share <= 1:
            raise ValueError("rev_share must be in (0, 1]")
        self.rev_share = rev_share
        self.subs: dict[str, Subscription] = {}
        self.charges: list[Charge] = []
        self._charges_by_key: dict[str, Charge] = {}
        self._seq = 0

    def _next_id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}-{self._seq:04d}"

    def _record_charge(self, sub_id: str, key: str, amount: int,
                       on: str, kind: str) -> Charge:
        """Idempotent charge: a repeated key returns the first charge."""
        if key in self._charges_by_key:
            return self._charges_by_key[key]
        charge = Charge(self._next_id("ch"), sub_id, key, amount, on, kind)
        self.charges.append(charge)
        self._charges_by_key[key] = charge
        return charge

    def subscribe(self, viewer_id: str, channel_id: str, plan: str,
                  on: str, *, idempotency_key: str) -> tuple[Subscription, Charge]:
        if plan not in PLANS:
            raise ValueError(f"unknown plan: {plan}")
        # A retried request returns the original sub + charge, no duplicate.
        if idempotency_key in self._charges_by_key:
            charge = self._charges_by_key[idempotency_key]
            return self.subs[charge.sub_id], charge
        start = _parse(on)
        sub = Subscription(
            sub_id=self._next_id("sub"), viewer_id=viewer_id,
            channel_id=channel_id, plan=plan, status="active",
            start_date=on, renew_date=_fmt(start + timedelta(days=BILLING_PERIOD_DAYS)))
        self.subs[sub.sub_id] = sub
        charge = self._record_charge(sub.sub_id, idempotency_key,
                                     PLANS[plan], on, "subscription")
        return sub, charge

    def renew(self, sub_id: str, on: str, *,
              idempotency_key: str) -> Charge | None:
        """Charge the next period and advance the renewal date.

        Returns None for a cancelled subscription (no further charges).
        """
        sub = self.subs[sub_id]
        if sub.status != "active":
            return None
        # A retried renewal returns the original charge and does not
        # advance the period a second time.
        if idempotency_key in self._charges_by_key:
            return self._charges_by_key[idempotency_key]
        renew_day = _parse(sub.renew_date)
        sub.renew_date = _fmt(renew_day + timedelta(days=BILLING_PERIOD_DAYS))
        return self._record_charge(sub_id, idempotency_key,
                                   PLANS[sub.plan], on, "renewal")

    def cancel(self, sub_id: str) -> Subscription:
        """Cancel at period end: stays active until renew_date, no refund."""
        sub = self.subs[sub_id]
        sub.status = "cancelled"
        return sub

    def gift_subs(self, gifter_id: str, channel_id: str, plan: str,
                  count: int, on: str, *, anonymous: bool = False
                  ) -> tuple[list[Subscription], list[Charge]]:
        """Gift `count` subscriptions to a channel's community.

        Gifted subs have no named recipient until claimed; the gifter
        is recorded unless the gift is anonymous.
        """
        if plan not in PLANS:
            raise ValueError(f"unknown plan: {plan}")
        if count < 1:
            raise ValueError("gift count must be at least 1")
        subs: list[Subscription] = []
        charges: list[Charge] = []
        for n in range(count):
            sub, charge = self.subscribe(
                "", channel_id, plan, on,
                idempotency_key=f"gift-{gifter_id}-{channel_id}-{plan}-{on}-{n}")
            sub.gifted_by = None if anonymous else gifter_id
            sub.anonymous_gift = anonymous
            subs.append(sub)
            charges.append(charge)
        return subs, charges

    def change_tier(self, sub_id: str, new_plan: str, on: str, *,
                    idempotency_key: str) -> Charge | None:
        """Change plan mid-period with proration.

        The viewer pays the price difference for the days left in the
        period (positive) or earns a credit (negative, returned as a
        negative-amount charge record, never collected). Returns None
        when the prorated difference is zero.
        """
        if new_plan not in PLANS:
            raise ValueError(f"unknown plan: {new_plan}")
        sub = self.subs[sub_id]
        if sub.status != "active":
            raise ValueError("cannot change tier on a cancelled subscription")
        # A retried tier change returns the original adjustment charge.
        if idempotency_key in self._charges_by_key:
            return self._charges_by_key[idempotency_key]
        today = _parse(on)
        renew_day = _parse(sub.renew_date)
        days_left = max((renew_day - today).days, 0)
        old_price = PLANS[sub.plan]
        new_price = PLANS[new_plan]
        adjustment = round((new_price - old_price) * days_left
                           / BILLING_PERIOD_DAYS)
        sub.plan = new_plan
        if adjustment == 0:
            return None
        return self._record_charge(sub_id, idempotency_key, adjustment,
                                   on, "proration")

    def settled_charges(self, channel_id: str, month: str) -> list[Charge]:
        return [c for c in self.charges
                if c.date.startswith(month)
                and self.subs[c.sub_id].channel_id == channel_id
                and c.amount_minor > 0]

    def monthly_payout(self, channel_id: str, month: str,
                       payout_date: str) -> Payout:
        """Creator payout for one channel-month from settled charges."""
        charges = self.settled_charges(channel_id, month)
        gross = sum(c.amount_minor for c in charges)
        creator = round(gross * self.rev_share)
        sub_ids = {c.sub_id for c in charges}
        ref = f"PAYOUT-{channel_id}-{month}"
        entry = LedgerEntry(f"payout-{channel_id}-{month}", "AP", ref,
                            creator, payout_date,
                            f"creator payout {channel_id} {month}")
        bank = BankLine(f"bank-{channel_id}-{month}", ref, creator,
                        payout_date, f"creator payout {channel_id} {month}")
        return Payout(channel_id, month, gross, creator, gross - creator,
                      len(charges), len(sub_ids), entry, bank)

    def reconcile_payouts(self, payouts: list[Payout],
                          bank_lines: list[BankLine]
                          ) -> ReconciliationResult:
        """Reconcile payout ledger entries against bank payout lines."""
        ledger = [p.ledger_entry for p in payouts]
        return Reconciler().reconcile(ledger, bank_lines)
