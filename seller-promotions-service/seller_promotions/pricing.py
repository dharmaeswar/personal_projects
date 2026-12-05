"""Discount engine: price an order against the promotions that apply.

Stacking rule (the honest, simple one a seller can explain to a buyer):
at most one sale event and at most one code/offer can apply to one order.
When several promotions of the same kind overlap, the best discount wins
and the rest are reported as rejected with a reason — never silently
ignored, never double-counted.

All money is Decimal, rounded half-up to cents. A discount never exceeds
the order total.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from .promotions import Promotion, PromotionKind

CENT = Decimal("0.01")


def _discount_amount(order_total: Decimal, pct: Decimal) -> Decimal:
    return (order_total * pct / Decimal("100")).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class AppliedPromotion:
    promotion_id: str
    kind: str
    discount_pct: Decimal
    discount_amount: Decimal


@dataclass
class OrderPricing:
    order_total: Decimal
    total_discount: Decimal
    final_total: Decimal
    applied: list[AppliedPromotion] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)


def apply_promotions(
    order_total: Decimal,
    promotions: list[Promotion],
    now: datetime,
    code: str | None = None,
    audience: str | None = None,
) -> OrderPricing:
    """Price one order. `code` is the promo code the buyer typed, if any;
    `audience` is the buyer's segment for targeted offers, if known."""
    if order_total < 0:
        raise ValueError("order_total cannot be negative")

    applied: list[AppliedPromotion] = []
    rejected: list[dict] = []
    best_by_kind: dict[str, Promotion] = {}

    for promo in promotions:
        ok, reason = promo.can_redeem(now, order_total)
        if not ok:
            rejected.append({"promotion_id": promo.id, "reason": reason})
            continue
        if promo.kind == PromotionKind.PROMO_CODE:
            if code is None or promo.code != code:
                rejected.append(
                    {"promotion_id": promo.id, "reason": "code not entered at checkout"}
                )
                continue
        if promo.kind == PromotionKind.TARGETED_OFFER:
            if audience is None or promo.audience != audience:
                rejected.append(
                    {"promotion_id": promo.id, "reason": "buyer not in offer audience"}
                )
                continue
        slot = "sale_event" if promo.kind == PromotionKind.SALE_EVENT else "code_or_offer"
        current = best_by_kind.get(slot)
        if current is None or promo.discount_pct > current.discount_pct:
            if current is not None:
                rejected.append(
                    {
                        "promotion_id": current.id,
                        "reason": f"beaten by {promo.discount_pct}% promotion {promo.id}",
                    }
                )
            best_by_kind[slot] = promo
        else:
            rejected.append(
                {
                    "promotion_id": promo.id,
                    "reason": f"beaten by {current.discount_pct}% promotion {current.id}",
                }
            )

    total_discount = Decimal("0")
    for promo in best_by_kind.values():
        amount = _discount_amount(order_total, promo.discount_pct)
        total_discount += amount
        applied.append(
            AppliedPromotion(
                promotion_id=promo.id,
                kind=promo.kind.value,
                discount_pct=promo.discount_pct,
                discount_amount=amount,
            )
        )

    if total_discount > order_total:
        total_discount = order_total
    final_total = (order_total - total_discount).quantize(CENT, rounding=ROUND_HALF_UP)
    return OrderPricing(
        order_total=order_total,
        total_discount=total_discount,
        final_total=final_total,
        applied=applied,
        rejected=rejected,
    )
