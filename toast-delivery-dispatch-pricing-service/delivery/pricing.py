"""Delivery pricing: quote a delivery fee from distance, time, and demand.

Fee (integer cents) = base + per-mile * distance + per-minute * time,
times a surge multiplier set by the demand ratio (active orders /
available drivers). Food subtotal is priced separately and never mixed
into the delivery fee, so refunds can split the two exactly.
"""
from dataclasses import dataclass

BASE_FEE_CENTS = 299
PER_MILE_CENTS = 45
PER_MINUTE_CENTS = 12
FREE_DELIVERY_THRESHOLD_CENTS = 3500  # orders over $35: delivery fee waived


def surge_multiplier(active_orders: int, available_drivers: int) -> float:
    """1.0x when supply covers demand, 1.25x under strain, 1.5x when scarce."""
    if available_drivers <= 0:
        return 1.5
    ratio = active_orders / available_drivers
    if ratio <= 1.0:
        return 1.0
    if ratio <= 2.0:
        return 1.25
    return 1.5


@dataclass(frozen=True)
class Quote:
    distance_miles: float
    eta_minutes: int
    food_subtotal_cents: int
    delivery_fee_cents: int
    surge: float
    total_cents: int

    def as_dict(self) -> dict:
        return {
            "distance_miles": self.distance_miles,
            "eta_minutes": self.eta_minutes,
            "food_subtotal_cents": self.food_subtotal_cents,
            "delivery_fee_cents": self.delivery_fee_cents,
            "surge": self.surge,
            "total_cents": self.total_cents,
        }


def quote_delivery(distance_miles: float, eta_minutes: int,
                   food_subtotal_cents: int, active_orders: int,
                   available_drivers: int) -> Quote:
    """Price one delivery. Raises ValueError on impossible inputs."""
    if distance_miles < 0:
        raise ValueError("distance_miles must be >= 0")
    if eta_minutes < 0:
        raise ValueError("eta_minutes must be >= 0")
    if food_subtotal_cents < 0:
        raise ValueError("food_subtotal_cents must be >= 0")
    surge = surge_multiplier(active_orders, available_drivers)
    if food_subtotal_cents >= FREE_DELIVERY_THRESHOLD_CENTS:
        fee = 0
    else:
        raw = BASE_FEE_CENTS + int(PER_MILE_CENTS * distance_miles) \
            + PER_MINUTE_CENTS * eta_minutes
        fee = int(round(raw * surge))
    return Quote(distance_miles=distance_miles, eta_minutes=eta_minutes,
                 food_subtotal_cents=food_subtotal_cents,
                 delivery_fee_cents=fee, surge=surge,
                 total_cents=food_subtotal_cents + fee)
