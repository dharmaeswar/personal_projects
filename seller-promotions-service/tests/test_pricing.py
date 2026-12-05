"""Tests for the discount engine."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from seller_promotions.pricing import apply_promotions
from seller_promotions.promotions import Promotion, PromotionKind

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
START = NOW - timedelta(days=1)
END = NOW + timedelta(days=7)


def promo(pid, pct, kind=PromotionKind.SALE_EVENT, **kw):
    base = {
        "id": pid,
        "seller_id": "shop-a",
        "name": pid,
        "kind": kind,
        "discount_pct": Decimal(str(pct)),
        "starts_at": START,
        "ends_at": END,
    }
    base.update(kw)
    return Promotion(**base)


def test_single_sale_event_discount():
    result = apply_promotions(Decimal("60.00"), [promo("s20", 20)], NOW)
    assert result.total_discount == Decimal("12.00")
    assert result.final_total == Decimal("48.00")
    assert [a.promotion_id for a in result.applied] == ["s20"]


def test_sale_event_and_code_stack():
    code = promo("c10", 10, PromotionKind.PROMO_CODE, code="SAVE10")
    result = apply_promotions(Decimal("60.00"), [promo("s20", 20), code], NOW, code="SAVE10")
    assert result.total_discount == Decimal("18.00")
    assert result.final_total == Decimal("42.00")
    assert len(result.applied) == 2


def test_best_sale_event_wins_and_loser_is_reported():
    promos = [promo("s10", 10), promo("s25", 25)]
    result = apply_promotions(Decimal("100.00"), promos, NOW)
    assert result.total_discount == Decimal("25.00")
    assert len(result.applied) == 1
    assert any(r["promotion_id"] == "s10" for r in result.rejected)


def test_code_not_entered_is_rejected_with_reason():
    code = promo("c10", 10, PromotionKind.PROMO_CODE, code="SAVE10")
    result = apply_promotions(Decimal("60.00"), [code], NOW)
    assert result.total_discount == Decimal("0")
    assert "not entered" in result.rejected[0]["reason"]


def test_wrong_code_does_not_apply():
    code = promo("c10", 10, PromotionKind.PROMO_CODE, code="SAVE10")
    result = apply_promotions(Decimal("60.00"), [code], NOW, code="WRONG")
    assert result.total_discount == Decimal("0")


def test_minimum_order_blocks_code_but_not_sale():
    code = promo("c10", 10, PromotionKind.PROMO_CODE, code="SAVE10", min_order_total=Decimal("25"))
    result = apply_promotions(Decimal("20.00"), [promo("s20", 20), code], NOW, code="SAVE10")
    assert result.total_discount == Decimal("4.00")
    assert any(r["promotion_id"] == "c10" for r in result.rejected)


def test_targeted_offer_needs_matching_audience():
    offer = promo("o15", 15, PromotionKind.TARGETED_OFFER, audience="repeat_buyers")
    result = apply_promotions(Decimal("100.00"), [offer], NOW, audience="new_buyers")
    assert result.total_discount == Decimal("0")
    result = apply_promotions(Decimal("100.00"), [offer], NOW, audience="repeat_buyers")
    assert result.total_discount == Decimal("15.00")


def test_discount_never_exceeds_order_total():
    result = apply_promotions(Decimal("10.00"), [promo("s90", 90), promo("c90", 90, PromotionKind.PROMO_CODE, code="BIG90")], NOW, code="BIG90")
    assert result.final_total == Decimal("0.00")
    assert result.total_discount == Decimal("10.00")


def test_rounding_is_half_up_to_cents():
    result = apply_promotions(Decimal("33.33"), [promo("s15", 15)], NOW)
    assert result.total_discount == Decimal("5.00")  # 4.9995 -> 5.00
    assert result.final_total == Decimal("28.33")


def test_negative_order_total_rejected():
    with pytest.raises(ValueError):
        apply_promotions(Decimal("-1"), [promo("s20", 20)], NOW)


def test_expired_promotion_rejected():
    result = apply_promotions(Decimal("100.00"), [promo("s20", 20)], NOW + timedelta(days=8))
    assert result.total_discount == Decimal("0")
    assert "ended" in result.rejected[0]["reason"]
