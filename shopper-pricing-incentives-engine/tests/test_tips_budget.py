import pytest
from decimal import Decimal
from shopper_pricing.tips import recommend_tip
from shopper_pricing.budget import BudgetGuard


def test_tip_formula():
    t = recommend_tip(Decimal("100.00"), Decimal("5"))
    assert t.suggested_tip == Decimal("6.50")  # 5% of 100 + 0.30*5


def test_tip_floor_and_cap():
    assert recommend_tip(Decimal("2.00"), Decimal("0")).suggested_tip == Decimal("1.00")
    assert recommend_tip(Decimal("500.00"), Decimal("20")).suggested_tip == Decimal("25.00")


def test_tip_rate_bounds():
    with pytest.raises(ValueError):
        recommend_tip(Decimal("50"), Decimal("2"), rate=Decimal("0.25"))
    with pytest.raises(ValueError):
        recommend_tip(Decimal("-5"), Decimal("2"))


def test_budget_cap_and_priority():
    g = BudgetGuard(contribution_profit=Decimal("1000.00"))  # cap 100.00
    out = g.allocate([("LOW", Decimal("60.00"), 1.5),
                      ("HIGH", Decimal("60.00"), 3.0)])
    by_zone = {d.zone_id: d for d in out}
    assert by_zone["HIGH"].status == "granted"
    assert by_zone["LOW"].status == "partial"
    assert by_zone["LOW"].granted == Decimal("40.00")
    assert g.spent == Decimal("100.00")


def test_budget_denies_when_exhausted():
    g = BudgetGuard(contribution_profit=Decimal("100.00"))  # cap 10.00
    g.allocate([("A", Decimal("10.00"), 3.0)])
    out = g.allocate([("B", Decimal("5.00"), 2.0)])
    assert out[0].status == "denied"
    assert out[0].granted == Decimal("0.00")
    assert g.spent == Decimal("10.00")
