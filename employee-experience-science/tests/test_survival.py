"""Tests for the survival (time-to-attrition) analysis."""

from experience_science.data import generate
from experience_science.survival import (
    kaplan_meier,
    log_rank,
    median_survival,
    survival_at,
    survival_by_segment,
)


def test_kaplan_meier_hand_computed():
    # 4 people: two leave at t=1 and t=2, one censored at t=2, one leaves at t=3.
    # S(1) = 1 - 1/4 = 0.75; at t=2 at-risk is 3 (one left, none censored before
    # t=2), S(2) = 0.75 * (1 - 1/3) = 0.5; at t=3 at-risk is 1, S(3) = 0.
    data = [(1.0, 1), (2.0, 1), (2.0, 0), (3.0, 1)]
    points = kaplan_meier(data)
    assert points[0] == (0.0, 1.0)
    assert points[1] == (1.0, 0.75)
    assert points[2] == (2.0, 0.5)
    assert points[3] == (3.0, 0.0)


def test_kaplan_meier_never_increases_and_starts_at_one():
    rows = generate()
    data = [(r["tenure_years"], r["attrition"]) for r in rows]
    points = kaplan_meier(data)
    assert points[0][1] == 1.0
    survivals = [s for _, s in points]
    assert all(b <= a for a, b in zip(survivals, survivals[1:]))
    assert all(0.0 <= s <= 1.0 for s in survivals)


def test_survival_at_uses_last_value_at_or_before_t():
    points = [(0.0, 1.0), (1.0, 0.9), (2.0, 0.8)]
    assert survival_at(points, 0.5) == 1.0
    assert survival_at(points, 1.0) == 0.9
    assert survival_at(points, 1.9) == 0.9
    assert survival_at(points, 5.0) == 0.8


def test_median_survival_none_when_curve_stays_above_half():
    assert median_survival([(0.0, 1.0), (1.0, 0.9), (5.0, 0.8)]) is None
    assert median_survival([(0.0, 1.0), (1.0, 0.6), (2.0, 0.5)]) == 2.0


def test_log_rank_identical_groups_is_zero():
    data = [(1.0, 1), (2.0, 0), (3.0, 1), (4.0, 0)]
    chi2, p = log_rank(data, list(data))
    assert chi2 == 0.0
    assert p == 1.0


def test_log_rank_p_value_in_range_and_no_events_is_one():
    rows = generate()
    a = [(r["tenure_years"], r["attrition"]) for r in rows if r["shift"] == "Night"]
    b = [(r["tenure_years"], r["attrition"]) for r in rows if r["shift"] == "Day"]
    chi2, p = log_rank(a, b)
    assert chi2 >= 0.0
    assert 0.0 <= p <= 1.0
    chi2_none, p_none = log_rank([(1.0, 0), (2.0, 0)], [(1.0, 0), (3.0, 0)])
    assert p_none == 1.0


def test_survival_by_segment_returns_three_segments_with_sane_values():
    rows = generate()
    results = survival_by_segment(rows)
    assert len(results) == 3
    for r in results:
        assert r["n_in"] > 50 and r["n_out"] > 50
        assert 0.0 <= r["retention_1y_in"] <= 1.0
        assert 0.0 <= r["retention_1y_out"] <= 1.0
        assert 0.0 <= r["logrank_p"] <= 1.0
        assert r["events_in"] + r["events_out"] > 0


def test_night_shift_retention_below_day_shift():
    # Planted effect: night shift lowers experience, which raises attrition.
    rows = generate()
    results = survival_by_segment(rows)
    night = next(r for r in results if r["segment"].startswith("Night shift"))
    assert night["retention_1y_in"] < night["retention_1y_out"]
    assert night["logrank_p"] < 0.05
