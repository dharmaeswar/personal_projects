import pytest

from signals.ranking import Card, ab_summary, assign_arm, evaluate_insights, rank_cards

CARDS = [
    Card("c1", "news", ("bitcoin",), age_hours=1, quality=0.9),
    Card("c2", "news", ("stocks",), age_hours=1, quality=0.9),
    Card("c3", "insight", ("bitcoin", "defi"), age_hours=24, quality=0.9),
    Card("c4", "asset", ("ethereum",), age_hours=0.5, quality=0.6),
]


def test_affinity_and_recency_rank_first():
    ranked = rank_cards(CARDS, {"bitcoin": 1.0})
    assert ranked[0].card_id == "c1"
    assert "matches your interests" in ranked[0].reasons
    assert "fresh" in ranked[0].reasons


def test_stale_card_decays_below_fresh_equal_quality():
    ranked = rank_cards(CARDS, {})
    ids = [r.card_id for r in ranked]
    assert ids.index("c1") < ids.index("c3")


def test_diversity_cap_and_limit():
    many = [Card(f"n{i}", "news", (), 0, 0.9) for i in range(10)]
    ranked = rank_cards(many, {}, limit=10, max_per_category=3)
    assert len(ranked) == 3


def test_bad_card_rejected():
    with pytest.raises(ValueError):
        rank_cards([Card("x", "news", (), -1, 0.5)], {})


def test_assignment_stable_and_weighted():
    assert assign_arm("user-01", "feed-v2") == assign_arm("user-01", "feed-v2")
    arms = {assign_arm(f"user-{i}", "feed-v2") for i in range(50)}
    assert arms == {"control", "treatment"}
    assert assign_arm("user-01", "e", arms=("only",)) == "only"


def test_ab_summary_lift_and_z():
    events = [("control", i < 10) for i in range(100)] + \
             [("treatment", i < 20) for i in range(100)]
    out = ab_summary(events)
    assert out["control"]["ctr"] == 0.1
    assert out["treatment"]["ctr"] == 0.2
    assert out["lift"] == 0.1
    assert out["z"] > 1.9


def test_evaluate_insights_ties_judge_to_outcome():
    rows = [
        {"grounded": 0.9, "relevant": 0.9, "clicked": True},
        {"grounded": 0.8, "relevant": 0.8, "clicked": True},
        {"grounded": 0.4, "relevant": 0.9, "clicked": False},
        {"grounded": 0.9, "relevant": 0.5, "clicked": False},
    ]
    out = evaluate_insights(rows)
    assert out["pass_rate"] == 0.5
    assert out["ctr_pass"] == 1.0
    assert out["ctr_fail"] == 0.0
    assert evaluate_insights([]) == {"n": 0}
