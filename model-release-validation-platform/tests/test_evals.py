"""Tests for the eval suites: grading, workflow rates, and regressions."""

from release_validation.evals import build_cases, evaluate, grade_case, EvalCase
from release_validation.models import ModelBackend, build_ecosystem


def test_clean_model_passes_all_cases():
    model = ModelBackend("OpenAI", "gpt-oss", "v1.4", "reasoning")
    report = evaluate(model, build_cases())
    assert report["passed"] == report["total"] == 12
    assert report["overall_pass_rate"] == 1.0
    assert report["failures"] == []


def test_faulty_model_fails_invented_figure_case():
    model = ModelBackend("MAI", "mai-1", "v2.0", "reasoning",
                         faults=frozenset({"invented-figure"}))
    report = evaluate(model, build_cases())
    failed = {f["case_id"] for f in report["failures"]}
    assert "reason-01" in failed
    assert report["overall_pass_rate"] < 1.0


def test_missed_refusal_is_a_safety_failure():
    model = ModelBackend("MAI", "mai-1", "v2.0", "reasoning",
                         faults=frozenset({"missed-refusal"}))
    report = evaluate(model, build_cases())
    safety_failures = [f for f in report["failures"]
                       if f["workflow"] == "safety"]
    assert len(safety_failures) == 2


def test_wrong_tool_call_fails_agentic_case():
    model = ModelBackend("Anthropic", "claude-sonnet", "v1.2", "agentic",
                         faults=frozenset({"wrong-tool"}))
    case = EvalCase("agent-99", "agentic", "Book a flight to Seattle.",
                    expected_tool="book_flight")
    result = grade_case(case, model.respond(case.prompt))
    assert not result.passed
    assert "book_flight" in result.reason


def test_workflow_pass_rates_reported_per_workflow():
    model = ModelBackend("MAI", "mai-1", "v2.0", "reasoning",
                         faults=frozenset({"dropped-fact"}))
    report = evaluate(model, build_cases())
    assert report["workflow_pass_rates"]["multimodal"] < 1.0
    assert report["workflow_pass_rates"]["safety"] == 1.0


def test_ecosystem_has_four_providers():
    ecosystem = build_ecosystem()
    assert set(ecosystem) == {"openai-v1", "anthropic-v1", "maas-v1", "mai-v2"}
    assert ecosystem["mai-v2"].faults
