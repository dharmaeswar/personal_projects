"""Incentive targeting: which zones/times get boosts.

A zone needs a boost when open orders outnumber available shoppers.
The score is demand divided by supply (floored at 1 shopper so an
empty zone scores high but never divides by zero); the boost tier is
a step function of that score, so a small demand wobble cannot flip
a zone between adjacent dollar amounts.
"""
from dataclasses import dataclass

BOOST_TIERS = ((3.0, "6.00"), (2.0, "4.00"), (1.5, "2.00"), (1.0, "0.00"))


@dataclass(frozen=True)
class BoostRecommendation:
    zone_id: str
    hour: int
    open_orders: int
    available_shoppers: int
    score: float
    boost_dollars: str
    reason: str


def score_zone(open_orders, available_shoppers):
    if open_orders < 0 or available_shoppers < 0:
        raise ValueError("counts must not be negative")
    supply = max(1, available_shoppers)
    return round(open_orders / supply, 3)


def recommend_boost(zone_id, hour, open_orders, available_shoppers):
    if not 0 <= hour <= 23:
        raise ValueError("hour must be 0-23")
    score = score_zone(open_orders, available_shoppers)
    boost = "0.00"
    for threshold, amount in BOOST_TIERS:
        if score >= threshold:
            boost = amount
            break
    if boost == "0.00":
        reason = "Supply covers demand; no boost needed."
    else:
        reason = (f"Demand {open_orders} orders vs {available_shoppers} shoppers "
                  f"(score {score}) — boost to get shoppers online here.")
    return BoostRecommendation(zone_id, hour, open_orders,
                               available_shoppers, score, boost, reason)
