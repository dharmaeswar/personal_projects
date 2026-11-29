"""Tests for the autoscaler."""
import pytest

from control_plane.autoscaler import desired_units, scale_decision


def test_one_unit_covers_small_demand():
    assert desired_units(50) == 1


def test_demand_rounds_up():
    assert desired_units(101) == 2
    assert desired_units(200) == 2
    assert desired_units(201) == 3


def test_clamped_to_max():
    assert desired_units(100_000, max_units=32) == 32


def test_zero_demand_keeps_minimum():
    assert desired_units(0) == 1


def test_custom_target_and_bounds():
    assert desired_units(500, target_rps_per_unit=250) == 2
    assert desired_units(10, target_rps_per_unit=100, min_units=3) == 3


def test_negative_demand_rejected():
    with pytest.raises(ValueError):
        desired_units(-1)


def test_invalid_bounds_rejected():
    with pytest.raises(ValueError):
        desired_units(100, min_units=5, max_units=2)


def test_scale_decisions():
    assert scale_decision(1, 500) == "scale_up"
    assert scale_decision(5, 50) == "scale_down"
    assert scale_decision(2, 150) == "hold"
