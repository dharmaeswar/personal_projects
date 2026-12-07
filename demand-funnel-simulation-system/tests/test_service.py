"""Tests for the agent-operable service layer."""

import json

import pytest

from funnel_sim.service import run_many, run_scenario, search, to_json, validate_run


def test_run_scenario_returns_json_serializable():
    result = run_scenario({"weekly_invite_cap": 300}, n_reservations=1000,
                          seed=31, n_reps=5)
    json.dumps(result)
    assert result["single_run"]["delivered"] >= 0
    assert result["replications"]["n_reps"] == 5


def test_run_scenario_defaults():
    result = run_scenario(n_reservations=500, seed=31, n_reps=5)
    assert result["params"]["weekly_invite_cap"] == 400


def test_run_many_returns_named_results():
    results = run_many(
        [{"name": "a", "params": {"weekly_invite_cap": 200}, "n_reps": 5},
         {"name": "b", "params": {"weekly_invite_cap": 700}, "n_reps": 5}],
        n_reservations=1000, seed=32, max_workers=2)
    assert [r["scenario"] for r in results] == ["a", "b"]


def test_search_maximize_delivered():
    found = search("maximize delivered volume", inventory_cap=300,
                   n_reservations=1000, seed=33)
    assert found["objective"] == "maximize delivered volume"
    assert found["delivered"] > 0


def test_search_rejects_unknown_objective():
    with pytest.raises(ValueError):
        search("make the numbers go up")


def test_validate_run_passthrough():
    result = validate_run([10, 10], [10, 10])
    assert result["passed"] is True


def test_to_json_round_trips():
    payload = {"a": 1, "b": [1, 2, 3]}
    assert json.loads(to_json(payload)) == payload
