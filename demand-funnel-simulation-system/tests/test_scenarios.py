"""Tests for parallel scenario runs and ranking."""

from funnel_sim.scenarios import Scenario, rank_scenarios, run_scenarios_parallel


def test_parallel_runs_return_all_scenarios():
    scenarios = [
        Scenario(name="low-cap", params={"weekly_invite_cap": 150}, n_reps=5),
        Scenario(name="high-cap", params={"weekly_invite_cap": 800}, n_reps=5),
    ]
    results = run_scenarios_parallel(scenarios, n_reservations=1000, seed=11, max_workers=2)
    assert [r["scenario"] for r in results] == ["low-cap", "high-cap"]
    assert all("delivered_mean" in r for r in results)


def test_higher_cap_ranks_first():
    scenarios = [
        Scenario(name="low-cap", params={"weekly_invite_cap": 150}, n_reps=10),
        Scenario(name="high-cap", params={"weekly_invite_cap": 800}, n_reps=10),
    ]
    # 5,000 reservations over 13 weeks (~385/week) so the 150/week cap binds.
    results = run_scenarios_parallel(scenarios, n_reservations=5000, seed=11, max_workers=2)
    ranked = rank_scenarios(results)
    assert ranked[0]["scenario"] == "high-cap"


def test_empty_scenario_list():
    assert run_scenarios_parallel([]) == []


def test_ranking_is_best_first():
    results = [
        {"scenario": "a", "delivered_mean": 100},
        {"scenario": "b", "delivered_mean": 300},
        {"scenario": "c", "delivered_mean": 200},
    ]
    ranked = rank_scenarios(results)
    assert [r["scenario"] for r in ranked] == ["b", "c", "a"]
