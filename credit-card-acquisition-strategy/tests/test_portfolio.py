"""Tests for the seeded synthetic applicant portfolio."""
from card_strategy.portfolio import (
    default_probability,
    generate_applications,
    score_band,
)


def test_score_band_boundaries():
    assert score_band(850) == "Prime"
    assert score_band(720) == "Prime"
    assert score_band(719) == "Near-prime"
    assert score_band(660) == "Near-prime"
    assert score_band(659) == "Subprime"
    assert score_band(300) == "Subprime"


def test_generation_is_deterministic():
    first = generate_applications(200, seed=7)
    second = generate_applications(200, seed=7)
    assert first == second


def test_different_seeds_differ():
    first = generate_applications(200, seed=7)
    second = generate_applications(200, seed=8)
    assert first != second


def test_fields_in_valid_ranges():
    apps = generate_applications(1000, seed=42)
    for app in apps:
        assert 300 <= app["credit_score"] <= 850
        assert app["segment"] == score_band(app["credit_score"])
        assert app["income"] > 0
        assert 0.02 <= app["dti"] <= 0.65
        assert 0.0 <= app["utilization"] <= 0.98
        assert 0.0 <= app["default_probability"] <= 1.0
        assert isinstance(app["defaulted"], bool)


def test_default_probability_rises_with_risk():
    base = {
        "credit_score": 700, "dti": 0.25, "utilization": 0.30,
        "delinquencies": 0, "history_years": 10, "inquiries": 1,
    }
    low_risk = default_probability(base)
    high_risk = default_probability({**base, "credit_score": 580,
                                     "dti": 0.55, "delinquencies": 3})
    assert 0.0 < low_risk < high_risk < 1.0


def test_portfolio_default_rate_is_realistic():
    apps = generate_applications(5000, seed=42)
    rate = sum(a["defaulted"] for a in apps) / len(apps)
    assert 0.02 <= rate <= 0.15, f"default rate {rate:.3f} outside sane range"


def test_all_three_segments_present():
    apps = generate_applications(5000, seed=42)
    segments = {a["segment"] for a in apps}
    assert segments == {"Prime", "Near-prime", "Subprime"}
