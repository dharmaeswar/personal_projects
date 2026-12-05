"""Promotion model and validation.

A promotion is one of three kinds a seller can run:

- SALE_EVENT: a percentage off some or all listings for a date window
  (e.g. "20% off everything this weekend").
- PROMO_CODE: a code a buyer types at checkout (e.g. THANKYOU10).
- TARGETED_OFFER: an offer aimed at one buyer segment (e.g. a thank-you
  coupon for repeat buyers, or an offer for buyers who favourited a
  listing but did not buy).

All money is Decimal, never float. Validation fails loudly with a reason
instead of silently creating a promotion that can never redeem.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum

CODE_PATTERN = re.compile(r"^[A-Z0-9]{4,16}$")
MAX_DISCOUNT_PCT = Decimal("90")
MIN_DISCOUNT_PCT = Decimal("1")


class PromotionKind(str, Enum):
    SALE_EVENT = "sale_event"
    PROMO_CODE = "promo_code"
    TARGETED_OFFER = "targeted_offer"


@dataclass
class Promotion:
    id: str
    seller_id: str
    name: str
    kind: PromotionKind
    discount_pct: Decimal
    starts_at: datetime
    ends_at: datetime
    code: str | None = None
    min_order_total: Decimal = Decimal("0")
    max_uses: int = 0  # 0 = unlimited
    uses: int = 0
    applies_to: list[str] = field(default_factory=list)  # listing ids; empty = all
    audience: str | None = None  # targeted offers only, e.g. "repeat_buyers"

    def status(self, now: datetime) -> str:
        if self.max_uses and self.uses >= self.max_uses:
            return "exhausted"
        if now < self.starts_at:
            return "scheduled"
        if now > self.ends_at:
            return "ended"
        return "active"

    def is_active(self, now: datetime) -> bool:
        return self.status(now) == "active"

    def can_redeem(self, now: datetime, order_total: Decimal) -> tuple[bool, str]:
        """Return (ok, reason). Reason is empty when ok."""
        if not self.is_active(now):
            return False, f"promotion is {self.status(now)}, not active"
        if order_total < self.min_order_total:
            return False, (
                f"order total {order_total} below minimum {self.min_order_total}"
            )
        if self.max_uses and self.uses >= self.max_uses:
            return False, "promotion use limit reached"
        return True, ""


def validate_promotion(promo: Promotion) -> list[str]:
    """Return a list of validation problems; empty means the promotion is valid."""
    problems: list[str] = []
    if not promo.id or not promo.seller_id or not promo.name:
        problems.append("id, seller_id and name are all required")
    if not (MIN_DISCOUNT_PCT <= promo.discount_pct <= MAX_DISCOUNT_PCT):
        problems.append(
            f"discount_pct {promo.discount_pct} must be between "
            f"{MIN_DISCOUNT_PCT} and {MAX_DISCOUNT_PCT}"
        )
    if promo.ends_at <= promo.starts_at:
        problems.append("ends_at must be after starts_at")
    if promo.min_order_total < 0:
        problems.append("min_order_total cannot be negative")
    if promo.max_uses < 0:
        problems.append("max_uses cannot be negative")
    if promo.kind == PromotionKind.PROMO_CODE:
        if not promo.code:
            problems.append("promo_code promotions need a code")
        elif not CODE_PATTERN.match(promo.code):
            problems.append(
                f"code {promo.code!r} must be 4-16 uppercase letters or digits"
            )
    if promo.kind == PromotionKind.TARGETED_OFFER and not promo.audience:
        problems.append("targeted_offer promotions need an audience segment")
    if promo.kind != PromotionKind.PROMO_CODE and promo.code:
        problems.append("only promo_code promotions carry a code")
    return problems


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
