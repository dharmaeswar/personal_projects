import pytest

from fde_scoping.value import ValueCase, ValueDriver


def _case():
    c = ValueCase("Acme", 1_000_000, 100_000, 500_000)
    c.add_driver(ValueDriver("hours saved", 10_000, 100, confidence=0.5))
    return c


def test_gross_and_risk_adjusted():
    c = _case()
    assert c.total_gross_value == 1_000_000
    assert c.total_risk_adjusted_value == 500_000


def test_roi_and_payback():
    c = _case()
    assert c.pilot_roi == 5.0
    assert c.payback_months == pytest.approx(2.4)


def test_ten_million_bar():
    c = _case()
    assert not c.is_ten_million_problem()
    c.add_driver(ValueDriver("downtime avoided", 4_000, 3_000, confidence=1.0))
    assert c.is_ten_million_problem()


def test_bad_confidence_rejected():
    import pytest
    with pytest.raises(ValueError):
        ValueDriver("x", 1, 1, confidence=1.5)


def test_zero_pilot_cost_rejected():
    import pytest
    c = ValueCase("Acme", 1, 0, 1)
    c.add_driver(ValueDriver("x", 10, 10))
    with pytest.raises(ValueError):
        _ = c.pilot_roi
