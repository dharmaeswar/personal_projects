import math

import pytest

from spc.charts import control_limits, out_of_control_points, subgroup_stats


def test_subgroup_stats_mean_and_range():
    stats = subgroup_stats([[10, 12, 11], [20, 22, 21]])
    assert stats == [(11.0, 2), (21.0, 2)]


def test_subgroup_stats_rejects_ragged():
    with pytest.raises(ValueError):
        subgroup_stats([[1, 2, 3], [1, 2]])


def test_subgroup_stats_rejects_empty():
    with pytest.raises(ValueError):
        subgroup_stats([])


def test_control_limits_known_values():
    # 20 subgroups of 5, R-bar = 4, X-double-bar = 100 -> A2 = 0.577.
    groups = [[98, 99, 100, 101, 102] for _ in range(20)]
    lim = control_limits(groups)
    assert lim["xbar_bar"] == 100.0
    assert lim["r_bar"] == 4.0
    assert math.isclose(lim["xbar_ucl"], 100 + 0.577 * 4)
    assert math.isclose(lim["xbar_lcl"], 100 - 0.577 * 4)
    assert math.isclose(lim["r_ucl"], 2.114 * 4)
    assert lim["r_lcl"] == 0.0


def test_out_of_control_flags_shifted_subgroup():
    groups = [[100, 100, 100, 100, 100] for _ in range(10)]
    groups.append([120, 120, 120, 120, 120])
    lim = control_limits(groups[:10])
    flagged = out_of_control_points(groups, lim)
    assert (10, "xbar") in flagged
