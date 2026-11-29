import pytest

from spc.rules import apply_rules, rule_four, rule_one, rule_three, rule_two


def test_rule_one_flags_beyond_three_sigma():
    assert rule_one([0, 0, 0, 3.5, 0], 0, 1) == [3]
    assert rule_one([0, 0, 0, 0], 0, 1) == []


def test_rule_one_rejects_non_positive_sigma():
    with pytest.raises(ValueError):
        rule_one([0, 1], 0, 0)


def test_rule_two_two_of_three_beyond_two_sigma():
    assert rule_two([2.5, 0, 2.5, 0], 0, 1) == [2]
    assert rule_two([2.5, -2.5, 0, 0], 0, 1) == []


def test_rule_three_four_of_five_beyond_one_sigma():
    assert rule_three([1.5, 1.5, 0, 1.5, 1.5], 0, 1) == [4]
    assert rule_three([1.5, 1.5, 0, 0, 0], 0, 1) == []


def test_rule_four_eight_same_side():
    assert rule_four([0.1] * 8, 0, 1) == [7]
    assert rule_four([0.1] * 7 + [-0.1], 0, 1) == []


def test_apply_rules_only_reports_firing_rules():
    result = apply_rules([0.1] * 8, 0, 1)
    assert result[4] == [7]
    assert result[1] == []
    assert result[2] == []
    assert result[3] == []
