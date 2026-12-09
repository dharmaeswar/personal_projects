"""Usage metering and daily billing.

Models the Cloud Billing Platform's core loop: metering data arrives
from internal and external services, is aggregated per customer per day,
and is priced into a daily bill.

Design notes:
- Ingestion is idempotent on the event's dedup id: a retried metering
  event is recorded once, so replays never double-count usage.
- Aggregation is computed from the stored events, so late or
  out-of-order events land in the right day and are picked up by the
  next bill generation (the bill version bumps when its inputs change).
- A daily bill is priced from a rate card (minor units per unit of
  usage). Meters with no rate are an error at bill time, not silently
  dropped, so an unpriced meter can never produce a wrong bill.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass, field


@dataclass(frozen=True)
class UsageEvent:
    """One metering record from a service: customer used ``quantity`` of
    ``meter`` at ``timestamp`` (epoch seconds, UTC)."""

    event_id: str
    customer_id: str
    service: str  # e.g. "atlas-compute", "atlas-storage"
    meter: str  # e.g. "compute-hours", "storage-gb-days"
    quantity: float
    timestamp: int
    dedup_id: str = ""

    def __post_init__(self) -> None:
        if not self.dedup_id:
            object.__setattr__(self, "dedup_id", self.event_id)

    @property
    def day(self) -> str:
        """UTC calendar day (YYYY-MM-DD) the usage belongs to."""
        return datetime.datetime.fromtimestamp(
            self.timestamp, tz=datetime.timezone.utc).date().isoformat()


@dataclass
class RateCard:
    """Minor units charged per unit of usage, keyed by (service, meter)."""

    rates_minor_per_unit: dict[tuple[str, str], int]

    def price_minor(self, service: str, meter: str) -> int:
        try:
            return self.rates_minor_per_unit[(service, meter)]
        except KeyError:
            raise ValueError(f"no rate for meter {service}/{meter}") from None


@dataclass
class BillLineItem:
    service: str
    meter: str
    quantity: float
    unit_price_minor: int
    amount_minor: int


@dataclass
class DailyBill:
    customer_id: str
    day: str  # YYYY-MM-DD
    line_items: list[BillLineItem]
    total_minor: int
    version: int = 1
    currency: str = "USD"


class MeteringCollector:
    """Collects usage events and generates daily bills.

    ``_seen`` maps dedup ids to the recorded ingest outcome, so a
    retried event returns the same outcome without counting twice.
    ``_usage`` maps (customer, day, service, meter) to total quantity.
    ``_bills`` maps (customer, day) to the last generated bill.
    """

    def __init__(self) -> None:
        self._seen: dict[str, dict] = {}
        self._usage: dict[tuple[str, str, str, str], float] = {}
        self._bills: dict[tuple[str, str], DailyBill] = {}

    def ingest(self, event: UsageEvent) -> dict:
        """Record one usage event. Returns {'status': ...}.

        Duplicate dedup ids return the recorded outcome ('duplicate');
        negative or zero quantities are rejected, never stored.
        """
        if event.dedup_id in self._seen:
            return self._seen[event.dedup_id]
        if event.quantity <= 0:
            result = {"status": "failed",
                      "reason": "quantity must be positive"}
            self._seen[event.dedup_id] = result
            return result
        key = (event.customer_id, event.day, event.service, event.meter)
        self._usage[key] = self._usage.get(key, 0.0) + event.quantity
        result = {"status": "accepted", "event_id": event.event_id,
                  "day": event.day}
        self._seen[event.dedup_id] = result
        return result

    def aggregate(self, customer_id: str, day: str
                  ) -> dict[tuple[str, str], float]:
        """Total quantity per (service, meter) for one customer-day."""
        return {(service, meter): qty
                for (cust, d, service, meter), qty in self._usage.items()
                if cust == customer_id and d == day}

    def generate_daily_bill(self, customer_id: str, day: str,
                            rates: RateCard) -> DailyBill:
        """Price one customer-day into a bill.

        Re-running with unchanged usage returns the same bill (same
        version). New usage since the last generation bumps the version
        and reprices from the stored totals.
        """
        usage = self.aggregate(customer_id, day)
        items: list[BillLineItem] = []
        total = 0
        for (service, meter), qty in sorted(usage.items()):
            unit_price = rates.price_minor(service, meter)
            amount = round(qty * unit_price)
            items.append(BillLineItem(service=service, meter=meter,
                                      quantity=qty,
                                      unit_price_minor=unit_price,
                                      amount_minor=amount))
            total += amount
        key = (customer_id, day)
        previous = self._bills.get(key)
        version = 1 if previous is None else previous.version
        if (previous is not None
                and (previous.line_items, previous.total_minor)
                != (items, total)):
            version = previous.version + 1
        bill = DailyBill(customer_id=customer_id, day=day,
                         line_items=items, total_minor=total,
                         version=version)
        self._bills[key] = bill
        return bill

    def total_usage_events(self) -> int:
        return len(self._seen)
