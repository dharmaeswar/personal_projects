import pytest

from enterprise_ai_deployment.applied_ai_product import (
    SSDLC_GATES, CostLedger, TraceLog, seeded_product)


def test_answered_with_citations():
    p = seeded_product()
    r = p.answer_question("How do releases ship after unit tests?")
    assert r["status"] == "answered"
    assert "KB-1" in r["citations"]


def test_refuses_without_evidence():
    p = seeded_product()
    r = p.answer_question("zebra quantum banana telescope")
    assert r["status"] == "refused_no_evidence"
    assert r["answer"] is None and r["citations"] == []


def test_empty_question_rejected():
    with pytest.raises(ValueError):
        seeded_product().answer_question("  ")


def test_budget_gate_blocks_over_spend():
    ledger = CostLedger(budget_usd=0.001)
    assert ledger.charge("tokens", 50, 0.00001)["allowed"]
    assert not ledger.charge("cloud", 10, 0.01)["allowed"]
    assert ledger.summary()["spent_usd"] == 0.0005


def test_cost_kinds_and_validation():
    ledger = CostLedger(budget_usd=10.0)
    ledger.charge("inference", 2, 0.5)
    ledger.charge("cloud", 1, 0.25)
    s = ledger.summary()
    assert s["by_kind"] == {"inference": 1.0, "cloud": 0.25}
    assert s["remaining_usd"] == 8.75
    with pytest.raises(ValueError):
        ledger.charge("travel", 1, 1.0)
    with pytest.raises(ValueError):
        ledger.charge("tokens", -1, 0.1)


def test_budget_exceeded_status():
    p = seeded_product(budget_usd=0.0001)
    assert p.answer_question("release process unit tests")["status"] \
        == "budget_exceeded"


def test_api_routes():
    p = seeded_product()
    assert p.handle("GET", "/api/health") == (200, {"status": "ok"})
    status, body = p.handle("POST", "/api/questions",
                            {"question": "Who owns token and cloud cost?"})
    assert status == 200 and body["status"] == "answered"
    assert p.handle("POST", "/api/questions", {})[0] == 400
    assert p.handle("GET", "/api/cost")[1]["budget_usd"] == 1.0
    assert p.handle("GET", "/api/nope")[0] == 404


def test_traces_recorded_and_mean_grounded():
    p = seeded_product()
    p.answer_question("agent grounding cite retrieved documents")
    p.answer_question("unrelated zebra quantum banana")
    status, body = p.handle("GET", "/api/traces")
    assert status == 200 and body["runs"] == 2
    assert body["mean_grounded"] == 0.5


def test_trace_log_ids_and_metrics():
    log = TraceLog()
    run = log.record("eval", {"q": "x"}, {"a": "y"}, {"score": 0.8})
    assert run["run_id"] == "run-0001"
    log.record("eval", {}, {}, {"score": 1.0})
    assert log.mean_metric("score") == 0.9
    assert log.mean_metric("missing") == 0.0


def test_ssdlc_release_gate():
    p = seeded_product()
    decision = p.release_decision()
    assert not decision["ship"]
    assert decision["blockers"] == list(SSDLC_GATES)
    p.gates = {g: True for g in SSDLC_GATES}
    assert p.release_decision() == {"ship": True, "blockers": []}
    p.gates["security_scan_clean"] = False
    assert p.release_decision()["blockers"] == ["security_scan_clean"]


def test_unknown_gate_rejected():
    p = seeded_product()
    p.gates = {"vibes": True}
    with pytest.raises(ValueError):
        p.release_decision()
