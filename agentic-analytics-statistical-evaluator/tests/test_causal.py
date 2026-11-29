"""Tests for the causal offline policy evaluation module."""

from agentic_stats.causal import (
    direct_policy_value,
    dr_policy_value,
    evaluate_policy,
    fit_outcome_model,
    generate_logged_data,
    ipw_policy_value,
    overlap_diagnostics,
    permutation_importance,
    simulate_policy_runs,
    target_policy,
)


def _tiny_rows():
    # Hand-built log: propensity 0.5 everywhere, so IPW is hand-computable.
    return [
        {"user_id": "u1", "sessions_30d": 5, "task_complexity": 0.8,
         "tenure_months": 12, "prior_success": 0.5, "action": 1,
         "propensity": 0.5, "completed": True, "minutes_saved": 5.0},
        {"user_id": "u2", "sessions_30d": 2, "task_complexity": 0.2,
         "tenure_months": 6, "prior_success": 0.4, "action": 0,
         "propensity": 0.5, "completed": False, "minutes_saved": 0.0},
        {"user_id": "u3", "sessions_30d": 8, "task_complexity": 0.9,
         "tenure_months": 24, "prior_success": 0.7, "action": 1,
         "propensity": 0.5, "completed": True, "minutes_saved": 8.0},
        {"user_id": "u4", "sessions_30d": 1, "task_complexity": 0.1,
         "tenure_months": 3, "prior_success": 0.3, "action": 0,
         "propensity": 0.5, "completed": True, "minutes_saved": 2.0},
    ]


def test_generation_is_deterministic():
    a = generate_logged_data()
    b = generate_logged_data()
    assert a == b
    assert len(a) == 500


def test_target_policy_threshold():
    assert target_policy({"task_complexity": 0.5}) == 1
    assert target_policy({"task_complexity": 0.49}) == 0


def test_ipw_hand_computed():
    rows = _tiny_rows()
    # Target policy: guided for u1 (0.8) and u3 (0.9), quick for u2, u4.
    # Matches the logged action on all four rows, y = 1, 0, 1, 1.
    # IPW = (1/0.5 + 0 + 1/0.5 + 1/0.5) / 4 = 6/4 = 1.5.
    assert ipw_policy_value(rows, target_policy) == 1.5


def test_ipw_ignores_mismatched_actions():
    rows = _tiny_rows()
    # Policy that always picks the guided agent: only u1, u3 match.
    always_guided = lambda r: 1
    # IPW = (1/0.5 + 1/0.5) / 4 = 1.0.
    assert ipw_policy_value(rows, always_guided) == 1.0


def test_dr_close_to_observed_when_policy_is_logging_policy():
    rows = generate_logged_data()
    model = fit_outcome_model(rows)
    observed = sum(1 for r in rows if r["completed"]) / len(rows)
    # Policy = "do what was logged": DR is unbiased for the observed mean.
    dr = dr_policy_value(rows, model, lambda r: r["action"])
    assert abs(dr - observed) < 0.05


def test_direct_value_in_unit_interval():
    rows = generate_logged_data()
    model = fit_outcome_model(rows)
    value = direct_policy_value(rows, model, target_policy)
    assert 0.0 <= value <= 1.0


def test_overlap_diagnostics_keys():
    rows = generate_logged_data()
    diag = overlap_diagnostics(rows)
    assert diag["min_propensity"] > 0.0
    assert diag["max_propensity"] < 1.0
    assert diag["effective_sample_size"] > 0
    assert diag["clipped_rows"] >= 0


def test_permutation_importance_deterministic_and_complete():
    rows = generate_logged_data()
    model = fit_outcome_model(rows)
    a = permutation_importance(model, rows)
    b = permutation_importance(model, rows)
    assert a == b
    assert [f for f, _ in a] == sorted(
        [f for f, _ in a], key=lambda f: -dict(a)[f])
    assert len(a) == 4
    assert all(v >= 0.0 for _, v in a)
    # Complexity is a true driver of the outcome; it must rank first.
    assert a[0][0] == "task_complexity"


def test_simulate_policy_runs_distribution():
    rows = generate_logged_data()
    model = fit_outcome_model(rows)
    runs = simulate_policy_runs(rows, model, target_policy, runs=25)
    assert len(runs) == 25
    assert all(0.0 <= v <= 1.0 for v in runs)
    assert len(set(runs)) > 1  # non-deterministic: runs genuinely differ
    assert simulate_policy_runs(rows, model, target_policy, runs=25) == runs


def test_evaluate_policy_target_beats_logging():
    result = evaluate_policy()
    assert result["dr_improvement"] > 0
    assert result["significant"] is True
    assert result["ci_95"][0] > 0
    assert result["overlap"]["overlap_ok"] is True
    assert result["runs_beating_logging"] >= 20
    assert result["verdict"].startswith("SHIP")
    # The three estimators should agree in direction and rough size.
    assert abs(result["ipw_value"] - result["dr_value"]) < 0.15
    assert abs(result["direct_value"] - result["dr_value"]) < 0.15
