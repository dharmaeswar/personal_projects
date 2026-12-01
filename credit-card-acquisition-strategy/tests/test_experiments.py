"""Tests for the champion/challenger A/B experiment evaluation."""
from card_strategy.experiments import (
    evaluate_experiment,
    summarize,
    two_proportion_ztest,
)
from card_strategy.portfolio import generate_applications
from card_strategy.strategy import (
    CHALLENGER_POLICY,
    CHAMPION_POLICY,
    run_strategy,
)


def test_ztest_identical_proportions():
    z, p = two_proportion_ztest(50, 100, 50, 100)
    assert z == 0.0
    assert p == 1.0


def test_ztest_clear_difference_is_significant():
    z, p = two_proportion_ztest(50, 1000, 150, 1000)
    assert abs(z) > 5.0
    assert p < 0.001


def test_ztest_empty_arm_returns_neutral():
    assert two_proportion_ztest(0, 0, 5, 10) == (0.0, 1.0)


def test_summarize_counts_match_decisions():
    apps = generate_applications(500, seed=11)
    decisions = run_strategy(apps, CHAMPION_POLICY)
    summary = summarize(decisions, apps)
    assert summary["applications"] == 500
    assert summary["approved"] == sum(d["approved"] for d in decisions)
    assert 0.0 <= summary["approval_rate"] <= 1.0
    assert 0.0 <= summary["loss_rate"] <= 1.0


def test_challenger_approves_at_least_as_many():
    apps = generate_applications(2000, seed=42)
    champ = summarize(run_strategy(apps, CHAMPION_POLICY), apps)
    chall = summarize(run_strategy(apps, CHALLENGER_POLICY), apps)
    assert chall["approved"] >= champ["approved"]
    assert chall["approval_rate"] >= champ["approval_rate"]


def test_experiment_returns_a_decision_with_reason():
    apps = generate_applications(5000, seed=42)
    champ = run_strategy(apps, CHAMPION_POLICY)
    chall = run_strategy(apps, CHALLENGER_POLICY)
    result = evaluate_experiment(champ, chall, apps)
    assert result["recommendation"] in ("ROLLOUT", "HOLD")
    assert result["reason"]
    assert 0.0 <= result["loss_rate_p_value"] <= 1.0
    assert 0.0 <= result["approval_rate_p_value"] <= 1.0


def test_experiment_is_deterministic():
    apps = generate_applications(2000, seed=42)
    champ = run_strategy(apps, CHAMPION_POLICY)
    chall = run_strategy(apps, CHALLENGER_POLICY)
    first = evaluate_experiment(champ, chall, apps)
    second = evaluate_experiment(champ, chall, apps)
    assert first == second
