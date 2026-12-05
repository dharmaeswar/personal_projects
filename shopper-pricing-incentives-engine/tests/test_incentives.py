import pytest
from shopper_pricing.incentives import score_zone, recommend_boost


def test_score_is_demand_over_supply():
    assert score_zone(30, 10) == 3.0
    assert score_zone(5, 10) == 0.5


def test_empty_zone_scores_high_not_crash():
    assert score_zone(6, 0) == 6.0


def test_tiers():
    assert recommend_boost("Z1", 18, 30, 10).boost_dollars == "6.00"
    assert recommend_boost("Z1", 18, 20, 10).boost_dollars == "4.00"
    assert recommend_boost("Z1", 18, 15, 10).boost_dollars == "2.00"
    assert recommend_boost("Z1", 18, 10, 10).boost_dollars == "0.00"


def test_balanced_zone_no_boost():
    r = recommend_boost("Z2", 12, 8, 10)
    assert r.boost_dollars == "0.00"
    assert "no boost" in r.reason.lower()


def test_invalid_inputs():
    with pytest.raises(ValueError):
        recommend_boost("Z3", 24, 10, 5)
    with pytest.raises(ValueError):
        score_zone(-1, 5)
