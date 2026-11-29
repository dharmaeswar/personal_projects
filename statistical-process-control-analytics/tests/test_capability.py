import math

import pytest

from spc.capability import capability


def test_capability_centred_process():
    # Values centred at 100, overall sigma 1, spec 94-106 -> Cp = 2.0.
    values = [99, 100, 101, 99, 100, 101, 99, 100, 101, 100]
    cap = capability(values, 94, 106)
    assert math.isclose(cap["mean"], 100.0)
    assert math.isclose(cap["cp"], cap["pp"])
    assert cap["cpk"] <= cap["cp"]


def test_capability_off_centre_lowers_cpk():
    values = [101, 102, 103, 101, 102, 103, 101, 102, 103, 102]
    cap = capability(values, 94, 106)
    assert cap["cpk"] < cap["cp"]
    assert cap["cpk"] > 0


def test_capability_with_subgroups_uses_within_sigma():
    groups = [[99, 100, 101, 100, 100] for _ in range(10)]
    flat = [v for g in groups for v in g]
    cap = capability(flat, 94, 106, subgroups=groups)
    # R-bar = 2, d2(5) = 2.326 -> within sigma ~0.86, Cp ~2.33, centred so Cpk ~ Cp.
    assert math.isclose(cap["within_sigma"], 2 / 2.326, rel_tol=1e-3)
    assert math.isclose(cap["cp"], 12 / (6 * 2 / 2.326), rel_tol=1e-3)
    assert math.isclose(cap["cpk"], cap["cp"], rel_tol=1e-3)


def test_capability_rejects_bad_limits():
    with pytest.raises(ValueError):
        capability([1, 2, 3], 10, 5)


def test_capability_rejects_too_few_values():
    with pytest.raises(ValueError):
        capability([1], 0, 10)
