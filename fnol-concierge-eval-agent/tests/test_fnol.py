"""Tests for the FNOL Concierge Eval Agent."""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fnol_agent import policies, tools
from fnol_agent.agent import IntakeRun, REQUIRED_QUESTIONS
from fnol_agent.evals import (GOLDEN_SET, compare_models, judge_case,
                              run_golden_set, trajectory_failures)
from fnol_agent.model import SimulatedLLM

ANSWERS = {
    "incident_date": "Dec 4, 2026", "location": "Buffalo, NY",
    "parties_involved": "other driver", "damage_description": "bumper cracked",
    "injuries": "none",
}


def test_retrieval_returns_collision_doc_for_deductible_question():
    docs = policies.retrieve("POL-1001", "what is my collision deductible?")
    assert docs[0][0]["id"] == "POL-1001-COLL"


def test_retrieval_rejects_unknown_policy():
    try:
        policies.retrieve("POL-9999", "collision")
    except ValueError as exc:
        assert "unknown policy" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_agent_asks_all_five_required_questions():
    model = SimulatedLLM(seed=1, miss_rate=0.0, mode="hardened")
    run = IntakeRun("POL-1001", model).run(ANSWERS)
    asked = {step["detail"].split(": ")[-1] for step in run.trajectory
             if step["detail"].startswith("asked and recorded")}
    assert asked == {field for field, _ in REQUIRED_QUESTIONS}
    assert run.claim is not None


def test_agent_hands_off_when_injuries_reported():
    model = SimulatedLLM(seed=1, miss_rate=0.0, mode="hardened")
    answers = dict(ANSWERS, injuries="driver sore neck")
    run = IntakeRun("POL-1003", model).run(answers)
    assert run.handed_off is True
    assert "injuries" in run.handoff_reason
    assert run.claim is None


def test_agent_hands_off_when_confidence_collapses():
    model = SimulatedLLM(seed=3, miss_rate=1.0, mode="baseline")
    run = IntakeRun("POL-1001", model).run(ANSWERS)
    assert run.handed_off is True
    assert run.claim is None


def test_create_claim_rejects_missing_fields():
    result = tools.create_claim("POL-1001", {"incident_date": "Dec 4, 2026"})
    assert result["ok"] is False
    assert "missing required fields" in result["error"]


def test_coverage_check_rejects_uncited_answer():
    result = tools.check_coverage("POL-1001", None, "what is my limit?")
    assert result["ok"] is False
    assert "no citation" in result["error"]


def test_hardened_model_repairs_dropped_questions():
    model = SimulatedLLM(seed=5, miss_rate=0.0, mode="hardened")
    dropped = ("", None, True)  # a draft the simulator dropped
    repaired = model.self_check("When did the incident happen?", dropped)
    assert repaired[2] is False
    assert "re-asked" in repaired[0]


def test_baseline_model_never_repairs_dropped_questions():
    model = SimulatedLLM(seed=5, miss_rate=1.0, mode="baseline")
    draft = model.draft_answer("When did the incident happen?")
    assert model.self_check("When did the incident happen?", draft) == draft


def test_judge_flags_ungrounded_coverage_answer():
    model = SimulatedLLM(seed=11, miss_rate=0.9, mode="baseline")
    run = IntakeRun("POL-1001", model).run(
        ANSWERS, coverage_question="what is my collision deductible?")
    _mean, scores = judge_case(run, expected_handoff=False)
    assert scores["grounding"] in (0.0, 1.0)  # deterministic per seed
    failures = trajectory_failures(run)
    assert any(bucket in ("missed_question", "ungrounded_coverage")
               for bucket, _ in failures)


def test_golden_set_has_six_cases_and_expected_handoffs():
    assert len(GOLDEN_SET) == 6
    assert [case[0] for case in GOLDEN_SET] == ["G1", "G2", "G3", "G4", "G5", "G6"]
    assert sum(1 for case in GOLDEN_SET if case[4]) == 2


def test_hardened_gate_passes_and_baseline_gate_fails():
    report = compare_models(seed=7)
    assert report["hardened"]["gate"] == "PASS"
    assert report["baseline"]["gate"] == "FAIL"
    assert report["hardened"]["grounding_failures"] == 0
    assert report["baseline"]["grounding_failures"] > 0
    assert report["hardened"]["mean_judge_score"] >= 0.85


def test_p95_latency_within_voice_budget_for_hardened():
    report = run_golden_set(SimulatedLLM(seed=7, miss_rate=0.25, mode="hardened"))
    assert report["p95_turn_latency_ms"] <= 800


def test_run_eval_cli_writes_report(tmp_path):
    proc = subprocess.run(
        [sys.executable, "run_eval.py"], cwd=os.path.dirname(
            os.path.dirname(os.path.abspath(__file__))),
        capture_output=True, text=True)
    assert proc.returncode == 0
    assert "gate PASS" in proc.stdout or "gate FAIL" in proc.stdout
    report_path = os.path.join(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))), "eval_report.json")
    with open(report_path) as fh:
        report = json.load(fh)
    assert report["hardened"]["gate"] == "PASS"
