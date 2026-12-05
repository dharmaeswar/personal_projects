"""Shopper-pay calculation with fairness guardrails.

All money is Decimal, never float: pay is financially critical, so a
one-cent rounding error is a correctness bug, not a cosmetic one.
"""
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")
MIN_PAY = Decimal("7.00")          # minimum pay floor per order
BASE_PAY = Decimal("4.00")
PER_MILE = Decimal("0.60")
PER_ITEM = Decimal("0.25")
MAX_BOOST = Decimal("12.00")


def _money(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class PayBreakdown:
    order_id: str
    base_pay: Decimal
    mileage_pay: Decimal
    item_pay: Decimal
    boost_pay: Decimal
    floor_top_up: Decimal
    total_pay: Decimal
    audit: tuple = field(default_factory=tuple)

    def as_dict(self):
        return {
            "order_id": self.order_id,
            "base_pay": str(self.base_pay),
            "mileage_pay": str(self.mileage_pay),
            "item_pay": str(self.item_pay),
            "boost_pay": str(self.boost_pay),
            "floor_top_up": str(self.floor_top_up),
            "total_pay": str(self.total_pay),
        }


def calculate_shopper_pay(order_id, miles, items, boost=Decimal("0")):
    """Return a PayBreakdown for one order.

    Raises ValueError on negative inputs or a boost above the cap, so a
    bad upstream value can never silently become a negative or inflated
    payout. The floor top-up guarantees total_pay >= MIN_PAY.
    """
    if miles < 0:
        raise ValueError("miles must not be negative")
    if items < 0:
        raise ValueError("items must not be negative")
    boost = _money(boost)
    if boost < 0:
        raise ValueError("boost must not be negative")
    if boost > MAX_BOOST:
        raise ValueError(f"boost {boost} exceeds cap {MAX_BOOST}")
    base = BASE_PAY
    mileage = _money(Decimal(str(miles)) * PER_MILE)
    item_pay = _money(Decimal(str(items)) * PER_ITEM)
    subtotal = base + mileage + item_pay + boost
    top_up = max(Decimal("0.00"), MIN_PAY - subtotal)
    total = _money(subtotal + top_up)
    audit = (
        f"base={base} mileage={mileage} items={item_pay} boost={boost}",
        f"subtotal={subtotal} floor_top_up={top_up} total={total}",
    )
    return PayBreakdown(order_id, base, mileage, item_pay, boost, top_up, total, audit)
