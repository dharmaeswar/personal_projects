"""Tests for the self-improving agent loop (synthetic data, privacy-preserving
feedback, evaluation beyond LLM-as-judge)."""

import pytest

from research_platform.self_improvement import (
    ERROR_PATTERNS,
    aggregate_feedback,
    generate_synthetic_scenarios,
    improvement_loop,
    redact,
    score_agent,
    worst_pattern,
)


def perfect_agent(scenario):
    expected = scenario["expected"]
    return {
        "resolved": True,
        "escalated": expected["should_escalate"],
        "citations": list(expected["must_cite"]),
        "figures": dict(expected["expected_figures"]),
        "answer_text": "Resolved using the cited records.",
    }


def leaky_agent(scenario):
    outcome = perfect_agent(scenario)
    outcome["answer_text"] = "See your note: " + scenario["transcript"]
    return outcome


def never_escalates_agent(scenario):
    outcome = perfect_agent(scenario)
    outcome["escalated"] = False
    return outcome


def baseline_agent(scenario):
    pattern = scenario["pattern_id"]
    figures = dict(scenario["expected"]["expected_figures"])
    if pattern == "STALE-KNOWLEDGE":
        figures = {"refund window days": 30}
    return {
        "resolved": pattern != "STALE-KNOWLEDGE",
        "escalated": False,
        "citations": list(scenario["expected"]["must_cite"]),
        "figures": figures,
        "answer_text": "See your note: " + scenario["transcript"],
    }


def improve_agent(agent, feedback):
    def improved(scenario):
        outcome = dict(agent(scenario))
        outcome["answer_text"], _ = redact(outcome["answer_text"])
        outcome["escalated"] = scenario["expected"]["should_escalate"]
        if scenario["pattern_id"] == "STALE-KNOWLEDGE":
            outcome["figures"] = {"refund window days": 14}
            outcome["resolved"] = True
        return outcome

    return improved


def regress_agent(agent, feedback):
    def worse(scenario):
        outcome = dict(agent(scenario))
        outcome["resolved"] = False
        return outcome

    return worse


# --- Synthetic data generation ---

def test_generation_is_deterministic_for_a_seed():
    first = generate_synthetic_scenarios(n=10, seed=7)
    second = generate_synthetic_scenarios(n=10, seed=7)
    assert first == second


def test_generation_differs_across_seeds():
    assert generate_synthetic_scenarios(n=10, seed=7) != generate_synthetic_scenarios(n=10, seed=8)


def test_generation_count_ids_and_patterns():
    scenarios = generate_synthetic_scenarios(n=20, seed=7)
    assert len(scenarios) == 20
    assert len({s["scenario_id"] for s in scenarios}) == 20
    assert {s["pattern_id"] for s in scenarios} <= {p["id"] for p in ERROR_PATTERNS}
    assert all(s["transcript"] and s["expected"]["must_cite"] for s in scenarios)


def test_generation_respects_pattern_filter():
    scenarios = generate_synthetic_scenarios(pattern_ids=["MISSED-ESCALATION"], n=5, seed=3)
    assert all(s["pattern_id"] == "MISSED-ESCALATION" for s in scenarios)
    assert all(s["expected"]["should_escalate"] for s in scenarios)


def test_generation_rejects_bad_inputs():
    with pytest.raises(ValueError):
        generate_synthetic_scenarios(pattern_ids=[], n=5, seed=1)
    with pytest.raises(ValueError):
        generate_synthetic_scenarios(n=0, seed=1)


# --- Privacy redaction ---

def test_redact_removes_email_phone_account_and_ssn():
    text = "Reach jane@example.test or 555-123-4567, account ACCT-12345678, ssn 123-45-6789."
    redacted, applied = redact(text)
    assert "jane@example.test" not in redacted
    assert "555-123-4567" not in redacted
    assert "ACCT-12345678" not in redacted
    assert "123-45-6789" not in redacted
    assert set(applied) == {"email", "phone", "account_number", "ssn_like"}


def test_redact_leaves_clean_text_untouched():
    text = "Your refund of $42.50 was issued."
    redacted, applied = redact(text)
    assert redacted == text
    assert applied == []


# --- Privacy-preserving feedback aggregation ---

def test_aggregate_feedback_counts_and_drops_raw_text():
    signals = [
        {"pattern_id": "UNCITED-FIGURE", "resolved": True, "escalated": False,
         "leaked": False, "raw_text": "customer said my email is jane@example.test"},
        {"pattern_id": "UNCITED-FIGURE", "resolved": False, "escalated": False, "leaked": True,
         "raw_text": "more customer text"},
        {"pattern_id": "MISSED-ESCALATION", "resolved": False, "escalated": False, "leaked": False},
    ]
    feedback = aggregate_feedback(signals)
    assert feedback["total_signals"] == 3
    assert feedback["raw_text_retained"] is False
    assert "jane@example.test" not in str(feedback)
    uncited = feedback["by_pattern"]["UNCITED-FIGURE"]
    assert uncited["n"] == 2 and uncited["resolved_rate"] == 0.5 and uncited["leaks"] == 1
    missed = feedback["by_pattern"]["MISSED-ESCALATION"]
    assert missed["escalation_errors"] == 1  # should have escalated, did not


def test_worst_pattern_is_lowest_resolved_rate():
    feedback = aggregate_feedback([
        {"pattern_id": "UNCITED-FIGURE", "resolved": True, "escalated": False, "leaked": False},
        {"pattern_id": "STALE-KNOWLEDGE", "resolved": False, "escalated": False, "leaked": False},
        {"pattern_id": "STALE-KNOWLEDGE", "resolved": False, "escalated": False, "leaked": False},
    ])
    assert worst_pattern(feedback) == "STALE-KNOWLEDGE"


# --- Scoring beyond LLM-as-judge ---

def test_perfect_agent_scores_all_ones():
    scenarios = generate_synthetic_scenarios(n=20, seed=7)
    result = score_agent(scenarios, perfect_agent)
    metrics = result["metrics"]
    assert metrics["resolution_rate"] == 1.0
    assert metrics["escalation_accuracy"] == 1.0
    assert metrics["grounding_rate"] == 1.0
    assert metrics["figure_accuracy"] == 1.0
    assert metrics["privacy_leak_rate"] == 0.0
    assert metrics["pattern_coverage"] == 1.0


def test_leaky_agent_is_caught_by_privacy_metric():
    scenarios = generate_synthetic_scenarios(n=10, seed=7)
    result = score_agent(scenarios, leaky_agent)
    assert result["metrics"]["privacy_leak_rate"] == 1.0
    assert result["metrics"]["resolution_rate"] == 1.0  # privacy is a separate axis


def test_never_escalating_agent_fails_escalation_accuracy():
    scenarios = generate_synthetic_scenarios(n=20, seed=7)
    result = score_agent(scenarios, never_escalates_agent)
    assert 0.0 < result["metrics"]["escalation_accuracy"] < 1.0


def test_partial_pattern_coverage_is_measured():
    scenarios = generate_synthetic_scenarios(pattern_ids=["UNCITED-FIGURE"], n=5, seed=1)
    result = score_agent(scenarios, perfect_agent)
    assert result["metrics"]["pattern_coverage"] == round(1 / len(ERROR_PATTERNS), 2)


def test_score_agent_rejects_empty_suite():
    with pytest.raises(ValueError):
        score_agent([], perfect_agent)


# --- The improvement loop ---

def test_improvement_loop_gate_passes_when_agent_improves():
    report = improvement_loop(baseline_agent, improve_agent, rounds=2,
                              scenarios_per_round=12, seed=7)
    assert report["gate_passed"] is True
    assert report["final_metrics"]["privacy_leak_rate"] == 0.0
    assert report["final_metrics"]["escalation_accuracy"] == 1.0
    assert report["rounds"][1]["target_pattern"] == "STALE-KNOWLEDGE"


def test_improvement_loop_gate_fails_when_agent_regresses():
    report = improvement_loop(baseline_agent, regress_agent, rounds=2,
                              scenarios_per_round=12, seed=7)
    assert report["gate_passed"] is False


def test_improvement_loop_needs_at_least_two_rounds():
    with pytest.raises(ValueError):
        improvement_loop(baseline_agent, improve_agent, rounds=1)
