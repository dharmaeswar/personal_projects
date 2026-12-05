"""Tip recommendations: a bounded, explainable suggestion.

Tip = basket_pct * order subtotal + per-mile amount, clamped to
[$1.00, $25.00] and rounded to the cent. The default 5% + $0.30/mile
mirrors a typical historical tip rate; the caller can pass the
observed rate for a zone. The result always carries its inputs, so a
customer-facing suggestion can be explained, not just asserted.
"""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")
MIN_TIP = Decimal("1.00")
MAX_TIP = Decimal("25.00")


@dataclass(frozen=True)
class TipRecommendation:
    subtotal: Decimal
    miles: Decimal
    rate: Decimal
    suggested_tip: Decimal
    explanation: str


def recommend_tip(subtotal, miles, rate=Decimal("0.05")):
    subtotal = Decimal(str(subtotal))
    miles = Decimal(str(miles))
    rate = Decimal(str(rate))
    if subtotal < 0 or miles < 0:
        raise ValueError("subtotal and miles must not be negative")
    if not Decimal("0") <= rate <= Decimal("0.20"):
        raise ValueError("tip rate must be between 0 and 0.20")
    raw = (subtotal * rate + miles * Decimal("0.30")).quantize(
        CENT, rounding=ROUND_HALF_UP)
    tip = max(MIN_TIP, min(MAX_TIP, raw))
    return TipRecommendation(
        subtotal, miles, rate, tip,
        f"{rate:.0%} of ${subtotal} basket + $0.30/mile, clamped to "
        f"${MIN_TIP}–${MAX_TIP}; raw ${raw}, suggested ${tip}.")
