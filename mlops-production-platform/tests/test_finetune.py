"""Tests for mlops.finetune: eval loop, grading, ship/hold verdicts."""
import pytest

from mlops.finetune import EVAL_CASES, FineTuneConfig, FineTuneRun, grade_answer


def test_config_defaults_and_validation():
    config = FineTuneConfig(base_model="llama-3-8b")
    assert config.method == "lora"
    assert config.rank == 8
    with pytest.raises(ValueError):
        FineTuneConfig(base_model="m", method="qlora")
    with pytest.raises(ValueError):
        FineTuneConfig(base_model="m", rank=0)
    with pytest.raises(ValueError):
        FineTuneConfig(base_model="m", epochs=0)
    with pytest.raises(ValueError):
        FineTuneConfig(base_model="m", learning_rate=0)


def test_grade_answer_passes_complete_grounded_answer():
    case = EVAL_CASES[1]  # rank-02: baseline already passes
    grade = grade_answer(case, case["baseline"])
    assert grade["passed"] is True
    assert grade["missing_facts"] == []
    assert grade["unsupported_numbers"] == []


def test_grade_answer_fails_missing_fact():
    case = EVAL_CASES[0]  # rank-01 baseline drops the 0.91 fact
    grade = grade_answer(case, case["baseline"])
    assert grade["passed"] is False
    assert grade["missing_facts"] == ["0.91"]


def test_grade_answer_fails_invented_number():
    case = EVAL_CASES[0]
    grade = grade_answer(case, "Ranked first: post score 0.99 with community match 0.91.")
    assert grade["passed"] is False
    assert "0.99" in grade["unsupported_numbers"]


def test_evaluate_ships_when_fixed_with_no_regressions():
    run = FineTuneRun(FineTuneConfig(base_model="llama-3-8b"))
    result = run.evaluate()
    assert result["n_cases"] == 4
    assert result["baseline_pass_rate"] == 0.75
    assert result["finetuned_pass_rate"] == 1.0
    assert result["improvement"] == 0.25
    assert result["fixes"] == ["rank-01"]
    assert result["regressions"] == []
    assert result["recommendation"] == "SHIP"


def test_evaluate_holds_when_improvement_too_small():
    run = FineTuneRun(FineTuneConfig(base_model="llama-3-8b"))
    result = run.evaluate(min_improvement=0.5)
    assert result["recommendation"] == "HOLD"
    assert "below required" in result["reason"]


def test_evaluate_holds_on_regression():
    regressed = dict(EVAL_CASES[1])
    regressed["finetuned"] = "Its score fell after some downvotes."  # drops facts
    cases = [EVAL_CASES[0], regressed, EVAL_CASES[2], EVAL_CASES[3]]
    run = FineTuneRun(FineTuneConfig(base_model="llama-3-8b"), cases=cases)
    result = run.evaluate()
    assert result["regressions"] == ["rank-02"]
    assert result["recommendation"] == "HOLD"
    assert "regressions" in result["reason"]


def test_evaluate_reports_config():
    run = FineTuneRun(FineTuneConfig(base_model="llama-3-8b", method="lora",
                                      rank=16, epochs=2, learning_rate=0.0001))
    result = run.evaluate()
    assert result["config"]["rank"] == 16
    assert result["config"]["epochs"] == 2
    assert len(result["base_grades"]) == 4
    assert len(result["tuned_grades"]) == 4
