"""Tests for Medicare Stars / CAHPS analytics (synthetic, seeded data)."""
import math

from stars.cahps import case_mix_adjust, composite_score, response_rate, top_box
from stars.data import CUT_POINTS, generate_members, generate_plans
from stars.drivers import cahps_shortfalls, measure_shortfalls
from stars.measures import (
    cahps_star,
    measure_rate,
    overall_stars,
    plan_stars,
    round_half_star,
    star_for_rate,
)
from stars.model import auc, predict_proba, train_logistic, train_test_split


def test_measure_rate_basic():
    assert measure_rate(80, 100) == 0.8
    assert measure_rate(0, 0) == 0.0
    assert measure_rate(5, 0) == 0.0


def test_star_for_rate_cut_points():
    cuts = [0.55, 0.65, 0.75, 0.85]
    assert star_for_rate(0.50, cuts) == 1
    assert star_for_rate(0.55, cuts) == 2
    assert star_for_rate(0.70, cuts) == 3
    assert star_for_rate(0.80, cuts) == 4
    assert star_for_rate(0.90, cuts) == 5
    assert star_for_rate(1.00, cuts) == 5


def test_star_for_rate_lower_better():
    cuts = [0.10, 0.20, 0.30, 0.40]
    assert star_for_rate(0.05, cuts, lower_better=True) == 5
    assert star_for_rate(0.25, cuts, lower_better=True) == 3
    assert star_for_rate(0.50, cuts, lower_better=True) == 1


def test_cahps_star_thresholds():
    assert cahps_star(55) == 1
    assert cahps_star(65) == 2
    assert cahps_star(75) == 3
    assert cahps_star(85) == 4
    assert cahps_star(95) == 5


def test_round_half_star():
    assert round_half_star(3.24) == 3.0
    assert round_half_star(3.25) == 3.5
    assert round_half_star(4.74) == 4.5
    assert round_half_star(5.4) == 5.0
    assert round_half_star(0.4) == 1.0


def test_overall_stars_perfect_and_worst():
    perfect = overall_stars({"CBP": 5, "HBD": 5, "BCS": 5, "COL": 5, "MAD": 5},
                            {"Getting Needed Care": 5})
    assert perfect == 5.0
    worst = overall_stars({"CBP": 1, "HBD": 1, "BCS": 1, "COL": 1, "MAD": 1},
                          {"Getting Needed Care": 1})
    assert worst == 1.0


def test_overall_stars_weights_medication_adherence():
    # MAD carries weight 3; moving it alone shifts the weighted mean.
    base = overall_stars({"CBP": 3, "HBD": 3, "BCS": 3, "COL": 3, "MAD": 3},
                         {"Getting Needed Care": 3})
    assert base == 3.0
    lifted = overall_stars({"CBP": 3, "HBD": 3, "BCS": 3, "COL": 3, "MAD": 5},
                           {"Getting Needed Care": 3})
    assert lifted > base


def test_plan_stars_shape_and_range():
    for plan in generate_plans():
        s = plan_stars(plan)
        assert 1.0 <= s["overall_stars"] <= 5.0
        assert s["overall_stars"] * 2 == int(s["overall_stars"] * 2)  # half-star grid
        assert set(s["measure_stars"]) == set(CUT_POINTS)
        assert len(s["cahps_stars"]) == 5
        assert s["improvement"] == round(s["overall_stars"] - s["prior_year_stars"], 1)


def test_plan_quality_orders_stars():
    plans = generate_plans()
    stars = [plan_stars(p)["overall_stars"] for p in plans]
    # Strongest synthetic plans outrank the weakest ones.
    assert stars[0] >= stars[-1]
    assert stars[0] >= 4.0
    assert stars[-1] <= 3.5


def test_top_box_default_and_top2():
    assert top_box([1, 2, 3, 4, 5]) == 20.0  # only the 5 counts
    assert top_box([1, 2, 3, 4, 5], top_values={4, 5}) == 40.0
    assert top_box([]) == 0.0
    assert top_box([9, 10, 10, 7], top_values={9, 10}) == 75.0


def test_composite_score_mean():
    assert composite_score([80.0, 70.0, 90.0]) == 80.0
    assert composite_score([]) == 0.0


def test_response_rate():
    assert response_rate(350, 1000) == 35.0
    assert response_rate(0, 0) == 0.0


def test_case_mix_adjust_reference_is_identity():
    assert case_mix_adjust(80.0, 65, 3) == 80.0


def test_case_mix_adjust_older_sicker_scores_up():
    # Older, sicker group: raw score is adjusted upward (expected gap removed).
    assert case_mix_adjust(80.0, 75, 4) > 80.0
    # Younger, healthier group: adjusted downward.
    assert case_mix_adjust(80.0, 65, 1) < 80.0


def test_generate_plans_deterministic():
    a = generate_plans()
    b = generate_plans()
    assert a == b
    assert len(a) == 10
    for plan in a:
        assert 0 < response_rate(plan["cahps_respondents"], plan["cahps_sampled"]) <= 100


def test_generate_members_labels_match_ratings():
    members = generate_members()
    assert len(members) == 2000
    for m in members:
        assert m["low_rating"] == (1 if m["rating"] <= 6 else 0)


def test_logistic_model_beats_chance():
    members = generate_members()
    train, test = train_test_split(members)
    model = train_logistic(train)
    scores = [predict_proba(model, m) for m in test]
    assert all(0.0 <= s <= 1.0 for s in scores)
    assert auc(test, scores) > 0.65


def test_logistic_weights_point_the_right_way():
    members = generate_members()
    train, _ = train_test_split(members)
    model = train_logistic(train)
    w = dict(zip(model["features"], model["weights"]))
    # Planted signal: more complaints and more chronic conditions -> low rating.
    assert w["complaints"] > 0
    assert w["chronic_conditions"] > 0


def test_auc_perfect_and_random():
    members = [{"low_rating": 1}, {"low_rating": 1}, {"low_rating": 0}, {"low_rating": 0}]
    assert auc(members, [0.9, 0.8, 0.2, 0.1]) == 1.0
    assert auc(members, [0.5, 0.5, 0.5, 0.5]) == 0.5
    assert auc(members, [0.1, 0.2, 0.8, 0.9]) == 0.0


def test_train_test_split_sizes_and_reproducible():
    members = generate_members()
    train, test = train_test_split(members)
    assert len(train) == 1400 and len(test) == 600
    train2, test2 = train_test_split(members)
    assert train == train2 and test == test2


def test_measure_shortfalls_ranked_and_bounded():
    plan = generate_plans()[9]  # weakest plan
    rows = measure_shortfalls(plan)
    assert len(rows) == 5
    shortfalls = [r["shortfall"] for r in rows]
    assert shortfalls == sorted(shortfalls, reverse=True)
    assert all(0.0 <= r["shortfall"] <= 15.0 for r in rows)


def test_cahps_shortfalls_ranked():
    plan = generate_plans()[9]
    rows = cahps_shortfalls(plan)
    assert len(rows) == 5
    shortfalls = [r["shortfall"] for r in rows]
    assert shortfalls == sorted(shortfalls, reverse=True)
    assert all(r["shortfall"] % 2.0 == 0.0 for r in rows)  # weight 2 x whole stars


def test_weakest_plan_has_real_shortfall():
    plan = generate_plans()[9]
    total = sum(r["shortfall"] for r in measure_shortfalls(plan))
    total += sum(r["shortfall"] for r in cahps_shortfalls(plan))
    assert total > 0
