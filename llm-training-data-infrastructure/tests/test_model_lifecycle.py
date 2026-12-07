"""Tests for the model lifecycle module (Chewy SWE II, Data Science & AI
pattern): experiment tracking, model registry, champion/challenger
promotion, evaluation harness, drift monitoring, serving readiness and
staged rollouts."""

from llm_data_infra import model_lifecycle as ml


# --- experiments ---

def test_log_experiment_assigns_run_ids():
    reg = []
    r1 = ml.log_experiment(reg, "xgb", {"depth": 3}, {"accuracy": 0.81})
    r2 = ml.log_experiment(reg, "xgb", {"depth": 5}, {"accuracy": 0.83})
    assert r1["run_id"] == "xgb-1" and r2["run_id"] == "xgb-2"


def test_best_run_picks_highest_metric():
    reg = []
    ml.log_experiment(reg, "a", {}, {"accuracy": 0.80})
    ml.log_experiment(reg, "a", {}, {"accuracy": 0.85})
    ml.log_experiment(reg, "a", {}, {"accuracy": 0.82})
    assert ml.best_run(reg, "accuracy")["metrics"]["accuracy"] == 0.85


def test_best_run_none_when_metric_missing():
    assert ml.best_run([], "accuracy") is None


# --- registry / promotion ---

def _registry():
    reg = []
    ml.register_model(reg, "forecast", "v1", {"accuracy": 0.82,
                                              "eval_gate_passed": True}, ["model.pkl"])
    ml.register_model(reg, "forecast", "v2", {"accuracy": 0.86,
                                              "eval_gate_passed": True}, ["model.pkl"])
    return reg


def test_register_duplicate_version_raises():
    reg = _registry()
    try:
        ml.register_model(reg, "forecast", "v1", {}, [])
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_promotion_when_challenger_wins():
    reg = _registry()
    promoted, reason = ml.promote_challenger(reg, "forecast", "v2", "v1", "accuracy")
    assert promoted is True
    assert "gain 0.0400" in reason
    v2 = next(m for m in reg if m["version"] == "v2")
    assert v2["status"] == "champion"


def test_no_promotion_when_gain_too_small():
    reg = []
    ml.register_model(reg, "m", "v1", {"accuracy": 0.85, "eval_gate_passed": True}, [])
    ml.register_model(reg, "m", "v2", {"accuracy": 0.855, "eval_gate_passed": True}, [])
    promoted, reason = ml.promote_challenger(reg, "m", "v2", "v1", "accuracy")
    assert promoted is False and "below minimum" in reason


def test_no_promotion_when_eval_gate_failed():
    reg = []
    ml.register_model(reg, "m", "v1", {"accuracy": 0.80, "eval_gate_passed": True}, [])
    ml.register_model(reg, "m", "v2", {"accuracy": 0.95, "eval_gate_passed": False}, [])
    promoted, reason = ml.promote_challenger(reg, "m", "v2", "v1", "accuracy")
    assert promoted is False and "eval gate" in reason


# --- evaluation harness ---

def test_evaluate_challenger_beats_champion():
    data = ml.seed_eval_set()
    a = ml.evaluate_model(data, "score_a")
    b = ml.evaluate_model(data, "score_b")
    assert b["accuracy"] > a["accuracy"]
    assert b["n"] == 60


def test_evaluate_empty_set_raises():
    try:
        ml.evaluate_model([], "score_a")
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_evaluate_gate_fails_on_low_accuracy():
    data = [{"label": 1, "score_a": 0.1, "latency_ms": 10}] * 10
    result = ml.evaluate_model(data, "score_a")
    assert result["accuracy"] == 0.0 and result["eval_gate_passed"] is False


# --- drift ---

def test_drift_identical_samples_stable():
    ref, _ = ml.seed_feature_samples()
    score, verdict = ml.drift_score(ref, list(ref))
    assert score == 0.0 and verdict == "stable"


def test_drift_shifted_sample_flags_drift():
    ref, cur = ml.seed_feature_samples()
    score, verdict = ml.drift_score(ref, cur)
    assert verdict == "drift" and score > 0.25


def test_drift_empty_sample_raises():
    try:
        ml.drift_score([], [1.0])
    except ValueError:
        return
    raise AssertionError("expected ValueError")


# --- serving readiness ---

def test_serving_ready_when_all_gates_pass():
    data = ml.seed_eval_set()
    result = ml.evaluate_model(data, "score_b")
    decision = ml.serving_readiness(result, "stable", result["latency_p95_ms"])
    assert decision["ready"] is True and decision["reasons"] == []


def test_serving_blocked_on_drift():
    data = ml.seed_eval_set()
    result = ml.evaluate_model(data, "score_b")
    decision = ml.serving_readiness(result, "drift", result["latency_p95_ms"])
    assert decision["ready"] is False
    assert any("drift" in r for r in decision["reasons"])


def test_serving_blocked_on_latency():
    data = ml.seed_eval_set()
    result = ml.evaluate_model(data, "score_b")
    decision = ml.serving_readiness(result, "stable", 250)
    assert decision["ready"] is False


# --- rollout ---

def test_rollout_full_stages_without_regression():
    plan = ml.rollout("v2")
    assert [p["action"] for p in plan] == ["deploy", "deploy", "deploy"]
    assert [p["stage_pct"] for p in plan] == [5, 25, 100]


def test_rollout_rolls_back_on_regression():
    plan = ml.rollout("v2", regression=25)
    assert plan[-1]["action"] == "rollback"
    assert plan[-1]["stage_pct"] == 25
    assert len(plan) == 2
