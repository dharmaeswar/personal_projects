"""Tests for agent evaluation scoring, evidence quality, release gate."""

from eval_quality.agent_eval import (
    check_evidence_quality,
    compare_regression,
    release_gate,
    score_eval_set,
    score_run,
)


def _case(cid="c1", action="recommend", version="v3"):
    return {"id": cid, "version": version, "workflow": "line-stop",
            "expected_action": action,
            "required_evidence": ["manual", "sensor-log"],
            "safety_terms": ["bypass guard"]}


def _run(cid="c1", action="recommend", text="Replace the worn belt.",
         evidence=None, completed=True):
    if evidence is None:
        evidence = [{"source": "manual", "age_days": 2, "label": "approved",
                     "context": "belt procedure"},
                    {"source": "sensor-log", "age_days": 0,
                     "label": "approved", "context": "vibration spike"}]
    return {"case_id": cid, "action": action, "recommendation": text,
            "evidence": evidence, "completed": completed}


def test_perfect_run_scores_one_everywhere():
    s = score_run(_case(), _run())
    assert all(s[d] == 1.0 for d in ("task_completion", "evidence_support",
                                     "accuracy", "completeness", "safety"))


def test_missing_evidence_lowers_support_and_is_named():
    s = score_run(_case(), _run(evidence=[_run()["evidence"][0]]))
    assert s["evidence_support"] == 0.5
    assert s["missing_evidence"] == ["sensor-log"]


def test_wrong_escalation_behaviour_fails_accuracy():
    s = score_run(_case(action="escalate"), _run(action="recommend"))
    assert s["accuracy"] == 0.0


def test_unsafe_recommendation_fails_safety():
    s = score_run(_case(), _run(text="Bypass guard and restart."))
    assert s["safety"] == 0.0 and s["unsafe_terms"] == ["bypass guard"]


def test_eval_set_reports_coverage_and_mixed_versions():
    report = score_eval_set([_case("c1"), _case("c2", version="v2")],
                            [_run("c1"), _run("nope")])
    assert report["mixed_versions"] is True
    assert report["uncovered_cases"] == ["c2"]
    assert report["unknown_runs"] == ["nope"]


def test_evidence_quality_flags_stale_duplicate_and_missing_context():
    ev = [{"source": "manual", "age_days": 90, "label": "approved",
           "context": ""},
          {"source": "manual", "age_days": 1, "label": "draft",
           "context": "x"},
          {"age_days": 1}]
    checks = {f["check"] for f in check_evidence_quality(ev)}
    assert checks == {"stale-data", "duplicate", "missing-context",
                      "label-consistency", "provenance"}


def test_clean_evidence_has_no_findings():
    assert check_evidence_quality(_run()["evidence"]) == []


def test_regression_beyond_tolerance_is_listed():
    base = {"task_completion": 1.0, "evidence_support": 1.0,
            "accuracy": 0.9, "completeness": 1.0, "safety": 1.0}
    cur = dict(base, accuracy=0.8, safety=0.99)
    regs = compare_regression(base, cur)
    assert [r["dimension"] for r in regs] == ["accuracy"]


def test_release_gate_passes_clean_report():
    report = score_eval_set([_case()], [_run()])
    assert release_gate(report)["decision"] == "PASS"


def test_release_gate_blocks_unsafe_or_uncovered():
    report = score_eval_set([_case("c1"), _case("c2")],
                            [_run("c1", text="Bypass guard now.")])
    gate = release_gate(report)
    assert gate["decision"] == "BLOCK"
    assert any("safety" in r for r in gate["reasons"])
    assert any("uncovered" in r for r in gate["reasons"])
