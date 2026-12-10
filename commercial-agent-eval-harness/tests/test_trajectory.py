import pytest
from agent_eval.trajectory import (SpanTree, StatefulWorld, score_trajectory,
    calibrate, diff_runs, run_scenario, run_scenarios)

def test_span_parentage_context_and_redaction():
    t = SpanTree(seed="x"); root = t.start("run", kind="scenario")
    child = t.start("create_ticket", kind="tool_call", parent=root, api_key="abc", ticket="INC-2")
    assert child.parent_id == root.span_id and root.children == [child]
    assert child.attributes["api_key"] == "[redacted]"
    assert child.context().startswith("00-" + t.trace_id)
    assert [s.name for s in t.query(kind="tool_call")] == ["create_ticket"]

def test_stateful_world_persists_and_idempotent():
    w = StatefulWorld()
    a = w.create_ticket("Laptop", idempotency_key="k1")
    b = w.create_ticket("Laptop", idempotency_key="k1")
    assert a["id"] == b["id"] and len(w.snapshot()["tickets"]) == 2
    assert w.get_ticket(a["id"])["title"] == "Laptop"
    w.close_ticket(a["id"]); assert w.get_ticket(a["id"])["state"] == "closed"

def test_hermetic_reset():
    w = StatefulWorld(); w.create_ticket("X"); w.reset()
    assert list(w.snapshot()["tickets"]) == ["INC-1"]
    with pytest.raises(KeyError): w.close_ticket("INC-99")

def test_scenario_scores_full_rubric():
    out = run_scenario("s1")
    assert out["score"] == 1.0 and out["tool_calls"] == ["create_ticket", "get_ticket", "close_ticket"]
    assert len(out["final_state"]["tickets"]) == 2  # idempotent retry added none

def test_calibration_kappa_and_bias():
    cal = calibrate([0.95, 0.9, 0.2, 0.85], [1, 1, 0, 0])
    assert cal["agreement"] == 0.75 and cal["false_pass"] == 1 and cal["false_fail"] == 0
    assert cal["cohen_kappa"] == pytest.approx(0.5)
    with pytest.raises(ValueError): calibrate([], [])

def test_diff_runs_fault_attribution():
    d = diff_runs(["create", "get", "close"], ["create", "delete", "close"])
    assert d["diverged_at"] == 1 and d["identical_prefix"] == ["create"]
    assert diff_runs(["a"], ["a"])["diverged_at"] is None
    assert diff_runs(["a", "b"], ["a"])["diverged_at"] == 1

def test_orchestration_isolation_retries_determinism():
    names = [f"s{i}" for i in range(8)]
    out = run_scenarios(names, concurrency=3, flaky={"s2"})
    assert [r["scenario"] for r in out] == names
    assert all(r["score"] == 1.0 for r in out)
    assert [r for r in out if r["scenario"] == "s2"][0]["attempts"] == 2
    assert run_scenarios(names, concurrency=3)[0]["spans"]["trace_id"] == out[0]["spans"]["trace_id"]
