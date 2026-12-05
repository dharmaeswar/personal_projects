import pytest
from decimal import Decimal
from shopper_pricing.pay import calculate_shopper_pay, MIN_PAY


def test_base_only_hits_floor():
    p = calculate_shopper_pay("O1", miles=0, items=0)
    assert p.total_pay == MIN_PAY
    assert p.floor_top_up == Decimal("3.00")


def test_mileage_and_items_add_up():
    p = calculate_shopper_pay("O2", miles=10, items=8)
    assert p.mileage_pay == Decimal("6.00")
    assert p.item_pay == Decimal("2.00")
    assert p.total_pay == Decimal("12.00")
    assert p.floor_top_up == Decimal("0.00")


def test_boost_included_and_capped():
    p = calculate_shopper_pay("O3", miles=5, items=4, boost=Decimal("4.00"))
    assert p.total_pay == Decimal("12.00")
    with pytest.raises(ValueError):
        calculate_shopper_pay("O3", miles=5, items=4, boost=Decimal("12.01"))


def test_negative_inputs_rejected():
    with pytest.raises(ValueError):
        calculate_shopper_pay("O4", miles=-1, items=4)
    with pytest.raises(ValueError):
        calculate_shopper_pay("O4", miles=1, items=-2)
    with pytest.raises(ValueError):
        calculate_shopper_pay("O4", miles=1, items=2, boost=Decimal("-1"))


def test_decimal_no_float_drift():
    p = calculate_shopper_pay("O5", miles=0.1, items=3)
    assert p.total_pay == MIN_PAY  # 4 + 0.06 + 0.75 = 4.81, topped to 7.00
    assert str(p.total_pay) == "7.00"


def test_audit_trail_present():
    p = calculate_shopper_pay("O6", miles=2, items=2)
    assert len(p.audit) == 2
    assert "total=" in p.audit[1]
