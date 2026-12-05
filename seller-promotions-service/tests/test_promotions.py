"""Tests for the promotion model and validation."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from seller_promotions.promotions import (
    Promotion,
    PromotionKind,
    validate_promotion,
)

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def make_promo(**overrides):
    base = {
        "id": "p1",
        "seller_id": "shop-a",
        "name": "Weekend Sale",
        "kind": PromotionKind.SALE_EVENT,
        "discount_pct": Decimal("20"),
        "starts_at": NOW - timedelta(days=1),
        "ends_at": NOW + timedelta(days=7),
    }
    base.update(overrides)
    return Promotion(**base)


def test_valid_promotion_has_no_problems():
    assert validate_promotion(make_promo()) == []


def test_discount_bounds():
    assert any("discount" in p for p in validate_promotion(make_promo(discount_pct=Decimal("0"))))
    assert any("discount" in p for p in validate_promotion(make_promo(discount_pct=Decimal("95"))))
    assert validate_promotion(make_promo(discount_pct=Decimal("90"))) == []


def test_end_must_follow_start():
    bad = make_promo(starts_at=NOW + timedelta(days=1), ends_at=NOW)
    assert any("ends_at" in p for p in validate_promotion(bad))


def test_promo_code_requires_valid_code():
    assert any("code" in p for p in validate_promotion(make_promo(kind=PromotionKind.PROMO_CODE)))
    bad = make_promo(kind=PromotionKind.PROMO_CODE, code="lowercase")
    assert any("code" in p for p in validate_promotion(bad))
    good = make_promo(kind=PromotionKind.PROMO_CODE, code="SAVE20")
    assert validate_promotion(good) == []


def test_targeted_offer_requires_audience():
    assert any("audience" in p for p in validate_promotion(make_promo(kind=PromotionKind.TARGETED_OFFER)))
    good = make_promo(kind=PromotionKind.TARGETED_OFFER, audience="repeat_buyers")
    assert validate_promotion(good) == []


def test_sale_event_must_not_carry_a_code():
    assert any("code" in p for p in validate_promotion(make_promo(code="SAVE20")))


def test_status_transitions():
    promo = make_promo()
    assert promo.status(NOW) == "active"
    assert promo.status(NOW - timedelta(days=2)) == "scheduled"
    assert promo.status(NOW + timedelta(days=8)) == "ended"
    promo.uses = 5
    limited = make_promo(max_uses=5, uses=5)
    assert limited.status(NOW) == "exhausted"


def test_can_redeem_rejects_below_minimum():
    promo = make_promo(min_order_total=Decimal("25"))
    ok, reason = promo.can_redeem(NOW, Decimal("20"))
    assert not ok and "minimum" in reason
    ok, _ = promo.can_redeem(NOW, Decimal("25"))
    assert ok


def test_can_redeem_rejects_ended_promotion():
    promo = make_promo()
    ok, reason = promo.can_redeem(NOW + timedelta(days=8), Decimal("100"))
    assert not ok and "ended" in reason
