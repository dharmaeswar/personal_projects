"""Tests for the multi-armed bandit policies."""

import numpy as np
import pytest

from exp_platform.bandits import (
    bandit_report,
    epsilon_greedy_choice,
    run_bandit,
    thompson_choice,
)


def test_epsilon_greedy_plays_untried_arms_first():
    rng = np.random.default_rng(0)
    # Arm 0 already tried and paying well; arm 1 untried — must be tried.
    assert epsilon_greedy_choice([10, 0], [9.0, 0.0], 0.0, rng) == 1


def test_epsilon_greedy_exploits_best_arm_when_epsilon_zero():
    rng = np.random.default_rng(0)
    assert epsilon_greedy_choice([10, 10], [9.0, 2.0], 0.0, rng) == 0


def test_epsilon_greedy_validates_inputs():
    rng = np.random.default_rng(0)
    with pytest.raises(ValueError):
        epsilon_greedy_choice([1], [1.0], 0.1, rng)
    with pytest.raises(ValueError):
        epsilon_greedy_choice([1, 1], [1.0, 0.0], 1.5, rng)


def test_thompson_choice_returns_valid_arm():
    rng = np.random.default_rng(0)
    arm = thompson_choice([5, 1], [5, 9], rng)
    assert arm in (0, 1)


def test_thompson_choice_validates_inputs():
    rng = np.random.default_rng(0)
    with pytest.raises(ValueError):
        thompson_choice([1], [1], rng)
    with pytest.raises(ValueError):
        thompson_choice([1, -1], [1, 1], rng)


def test_run_bandit_validates_inputs():
    with pytest.raises(ValueError):
        run_bandit([0.5], 100, "thompson")
    with pytest.raises(ValueError):
        run_bandit([0.5, 1.5], 100, "thompson")
    with pytest.raises(ValueError):
        run_bandit([0.5, 0.6], 0, "thompson")
    with pytest.raises(ValueError):
        run_bandit([0.5, 0.6], 100, "ucb")


def test_run_bandit_is_deterministic_with_seed():
    a = run_bandit([0.10, 0.12, 0.11], 1000, "thompson", seed=7)
    b = run_bandit([0.10, 0.12, 0.11], 1000, "thompson", seed=7)
    assert a == b


def test_thompson_finds_best_arm_and_beats_uniform_regret():
    rates = [0.10, 0.13, 0.11]
    thompson = run_bandit(rates, 5000, "thompson", seed=42)
    uniform = run_bandit(rates, 5000, "uniform", seed=42)
    assert thompson["best_arm"] == 1
    assert thompson["best_arm_pull_share"] > 0.5
    assert thompson["regret"] < uniform["regret"]


def test_epsilon_greedy_beats_uniform_regret():
    rates = [0.10, 0.13, 0.11]
    greedy = run_bandit(rates, 5000, "epsilon_greedy", epsilon=0.1, seed=42)
    uniform = run_bandit(rates, 5000, "uniform", seed=42)
    assert greedy["regret"] < uniform["regret"]
    assert greedy["best_arm_pull_share"] > 0.5


def test_bandit_report_picks_lowest_regret_policy():
    report = bandit_report([0.10, 0.13, 0.11], n_rounds=5000, seed=42)
    assert set(report["results"]) == {"epsilon_greedy", "thompson", "uniform"}
    winner = report["lowest_regret_policy"]
    regrets = {p: r["regret"] for p, r in report["results"].items()}
    assert regrets[winner] == min(regrets.values())
    assert report["results"]["uniform"]["best_arm_pull_share"] == pytest.approx(
        1 / 3, abs=0.05
    )
