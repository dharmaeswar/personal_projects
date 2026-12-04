import pytest

from delivery.pricing import quote_delivery, surge_multiplier


def test_base_fee_no_surge():
    q = quote_delivery(2.0, 10, 2000, active_orders=1, available_drivers=5)
    assert q.surge == 1.0
    assert q.delivery_fee_cents == 299 + 90 + 120  # base + 2mi*45 + 10min*12
    assert q.total_cents == 2000 + 509


def test_surge_tiers():
    assert surge_multiplier(1, 5) == 1.0
    assert surge_multiplier(3, 2) == 1.25
    assert surge_multiplier(9, 2) == 1.5
    assert surge_multiplier(2, 0) == 1.5


def test_surge_applies_to_fee_only():
    q = quote_delivery(2.0, 10, 2000, active_orders=3, available_drivers=2)
    assert q.surge == 1.25
    assert q.delivery_fee_cents == int(round(509 * 1.25))
    assert q.total_cents == 2000 + q.delivery_fee_cents


def test_free_delivery_over_threshold():
    q = quote_delivery(5.0, 25, 3500, active_orders=9, available_drivers=2)
    assert q.delivery_fee_cents == 0
    assert q.total_cents == 3500


def test_free_delivery_boundary():
    assert quote_delivery(1.0, 5, 3499, 1, 5).delivery_fee_cents > 0
    assert quote_delivery(1.0, 5, 3500, 1, 5).delivery_fee_cents == 0


def test_negative_inputs_rejected():
    with pytest.raises(ValueError):
        quote_delivery(-1.0, 10, 2000, 1, 5)
    with pytest.raises(ValueError):
        quote_delivery(1.0, -5, 2000, 1, 5)
    with pytest.raises(ValueError):
        quote_delivery(1.0, 5, -100, 1, 5)
