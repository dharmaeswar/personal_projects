"""Tests for the borrow-cost curve."""
import pytest

from financing.borrow_cost import BorrowCurve, borrow_fee_bps, supply_curve, total_borrow_cost


def test_gc_fee_at_zero_utilization():
    assert BorrowCurve().fee_bps(0.0) == pytest.approx(30.0)


def test_fee_at_kink():
    assert BorrowCurve().fee_bps(0.80) == pytest.approx(150.0)


def test_fee_at_full_utilization():
    assert BorrowCurve().fee_bps(1.0) == pytest.approx(900.0)


def test_fee_monotonic_in_utilization():
    fees = supply_curve([i / 20 for i in range(21)])
    assert all(b >= a for a, b in zip(fees, fees[1:]))


def test_specialness_adds_flat_premium():
    base = BorrowCurve().fee_bps(0.5)
    special = BorrowCurve(specialness_bps=400.0).fee_bps(0.5)
    assert special - base == pytest.approx(400.0)


def test_utilization_bounds_rejected():
    with pytest.raises(ValueError):
        BorrowCurve().fee_bps(1.2)
    with pytest.raises(ValueError):
        BorrowCurve().fee_bps(-0.1)


def test_borrow_fee_bps_helper():
    assert borrow_fee_bps(0.0) == pytest.approx(30.0)
    assert borrow_fee_bps(0.0, specialness_bps=100.0) == pytest.approx(130.0)


def test_total_borrow_cost_act_360():
    # $1,000,000 at 360 bps for 90 days = 1,000,000 * 0.036 * 90/360 = $9,000
    assert total_borrow_cost(1_000_000, 360.0, 90) == pytest.approx(9_000.0)


def test_total_borrow_cost_zero_days():
    assert total_borrow_cost(1_000_000, 360.0, 0) == pytest.approx(0.0)


def test_total_borrow_cost_rejects_negative_inputs():
    with pytest.raises(ValueError):
        total_borrow_cost(-100.0, 100.0, 30)
    with pytest.raises(ValueError):
        total_borrow_cost(100.0, 100.0, -30)
