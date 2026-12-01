"""Tests for retrieval, classifier, guardrails, tools, runtime, agent."""

import pytest

from airlineops.agent import RecoveryAgent
from airlineops.agentcore import AgentRuntime, StepBudgetExceeded
from airlineops.classifier import MessageClassifier, evaluate
from airlineops.data import (KNOWLEDGE_DOCS, LABELLED_MESSAGES,
                             build_disruptions, build_passengers,
                             build_schedule)
from airlineops.guardrails import Guardrails
from airlineops.retrieval import build_knowledge_store
from airlineops.tools import ToolRegistry


# --- retrieval ---------------------------------------------------------

def test_retrieval_returns_rebooking_policy_first():
    store = build_knowledge_store(KNOWLEDGE_DOCS)
    hits = store.search("cancelled flight rebook next available flight", top_k=3)
    assert hits, "expected at least one hit"
    assert hits[0].doc_id == "POL-001"
    assert hits[0].score > 0


def test_retrieval_no_match_returns_empty():
    store = build_knowledge_store(KNOWLEDGE_DOCS)
    assert store.search("quantum entanglement catering menu", top_k=3) == []


def test_retrieval_short_doc_beats_long_loose_doc():
    store = build_knowledge_store(KNOWLEDGE_DOCS)
    hits = store.search("meal voucher delay over three hours", top_k=3)
    assert hits[0].doc_id == "POL-003"


# --- classifier ----------------------------------------------------------

@pytest.fixture(scope="module")
def classifier():
    return MessageClassifier().fit(LABELLED_MESSAGES)


def test_classifier_rebook_intent(classifier):
    result = classifier.classify("Please rebook me on the next flight to Boston")
    assert result["intent"] == "rebook"


def test_classifier_refund_intent(classifier):
    result = classifier.classify("I would like a refund for my cancelled flight")
    assert result["intent"] == "refund"


def test_classifier_frustrated_sentiment(classifier):
    result = classifier.classify("This is so frustrating, I am stuck at the airport")
    assert result["sentiment"] == "frustrated"


def test_classifier_satisfied_sentiment(classifier):
    result = classifier.classify("Thank you, the rebooking worked and I am all set")
    assert result["sentiment"] == "satisfied"


def test_classifier_proba_sums_to_one(classifier):
    proba = classifier.sentiment.predict_proba("I need help rebooking my flight")
    assert abs(sum(proba.values()) - 1.0) < 1e-6
    assert set(proba) == {"frustrated", "neutral", "satisfied"}


def test_classifier_evaluation_runs():
    train, held = LABELLED_MESSAGES[:-6], LABELLED_MESSAGES[-6:]
    clf = MessageClassifier().fit(train)
    report = evaluate(clf, held)
    assert 0.0 <= report["sentiment"]["accuracy"] <= 1.0
    assert 0.0 <= report["intent"]["accuracy"] <= 1.0
    assert report["intent"]["accuracy"] >= 0.5


# --- guardrails ----------------------------------------------------------

def test_guardrails_allows_clean_message():
    g = Guardrails({"DL1042", "DL1188"}, "A. Rivera")
    result = g.check("Hi A. Rivera, you have been rebooked on DL1188 departing at 19:20.")
    assert result.allowed
    assert result.violations == []


def test_guardrails_blocks_ungrounded_flight():
    g = Guardrails({"DL1042", "DL1188"}, "A. Rivera")
    result = g.check("You have been rebooked on DL9999 departing at 19:20.")
    assert not result.allowed
    assert any("DL9999" in v for v in result.violations)
    assert "DL9999" not in result.safe_text


def test_guardrails_blocks_blocked_topic():
    g = Guardrails({"DL1042"}, "A. Rivera")
    result = g.check("There is an internal investigation into the delay.")
    assert not result.allowed
    assert any("blocked topic" in v for v in result.violations)


def test_guardrails_blocks_leaked_booking_ref():
    g = Guardrails({"DL1042"}, "A. Rivera")
    result = g.check("Your new booking reference is ABC123, please keep it safe.")
    assert not result.allowed
    assert any("booking reference" in v for v in result.violations)


# --- tools ---------------------------------------------------------------

def test_tool_registry_denies_missing_scope():
    registry = ToolRegistry()
    registry.register("rebook", {"booking.write"}, lambda **kw: "ok")
    with pytest.raises(PermissionError):
        registry.call("rebook", "agent", {"ops.read"}, passenger_ref="P", flight_number="F")
    assert registry.audit_log[-1].allowed is False


def test_tool_registry_allows_with_scope_and_audits():
    registry = ToolRegistry()
    registry.register("rebook", {"booking.write"}, lambda **kw: "ok")
    assert registry.call("rebook", "agent", {"booking.write"}) == "ok"
    assert registry.audit_log[-1].allowed is True


def test_tool_registry_unknown_tool_raises():
    registry = ToolRegistry()
    with pytest.raises(KeyError):
        registry.call("nope", "agent", set())


# --- runtime -------------------------------------------------------------

def test_runtime_step_budget_enforced():
    runtime = AgentRuntime("test-agent", step_budget=2)
    session = runtime.new_session()
    runtime.run_step(session, "s1", "plan", lambda: 1)
    runtime.run_step(session, "s2", "plan", lambda: 2)
    with pytest.raises(StepBudgetExceeded):
        runtime.run_step(session, "s3", "plan", lambda: 3)


def test_runtime_retries_failing_step_then_succeeds():
    runtime = AgentRuntime("test-agent", step_budget=5)
    session = runtime.new_session()
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ValueError("transient")
        return "done"

    assert runtime.run_step(session, "flaky", "tool", flaky, retries=3) == "done"
    assert calls["n"] == 3


def test_runtime_trace_records_tokens_and_latency():
    runtime = AgentRuntime("test-agent", step_budget=5)
    session = runtime.new_session()
    runtime.run_step(session, "s1", "plan", lambda: 1, tokens=50)
    assert session.total_tokens() == 50
    assert session.total_latency_ms() >= 0
    assert session.to_dict()["steps_used"] == 1


# --- agent end to end ----------------------------------------------------

@pytest.fixture(scope="module")
def agent(classifier):
    return RecoveryAgent(build_schedule(), classifier)


def test_agent_rebooks_cancelled_flight(agent):
    passenger = [p for p in build_passengers() if p.ref == "PAX-1001"][0]
    plan = agent.recover(passenger, "CANCELLED")
    assert plan.action == "REBOOKED"
    assert plan.new_flight == "DL1188"
    assert "DL1188" in plan.message_to_passenger
    assert plan.message_blocked is False
    assert "POL-001" in plan.policy_hits
    assert plan.classification["intent"] == "rebook"
    assert plan.trace["steps_used"] >= 4


def test_agent_never_rebooks_full_flight(agent):
    passenger = [p for p in build_passengers() if p.ref == "PAX-1001"][0]
    plan = agent.recover(passenger, "CANCELLED")
    new = agent.flights[plan.new_flight]
    assert new.seats_free > 0


def test_agent_refund_intent_skips_rebooking(agent):
    passenger = [p for p in build_passengers() if p.ref == "PAX-1004"][0]
    plan = agent.recover(passenger, "CANCELLED")
    assert plan.action == "INFORMATION_ONLY"
    assert plan.new_flight is None
    assert "refund" in plan.message_to_passenger.lower()


def test_agent_information_intent_still_recovers(agent):
    passenger = [p for p in build_passengers() if p.ref == "PAX-1003"][0]
    disruption = [d for d in build_disruptions() if d.flight == "DL0917"][0]
    plan = agent.recover(passenger, disruption.kind)
    assert plan.action in ("REBOOKED", "HOTEL_AND_NEXT_MORNING")
    assert plan.message_blocked is False


def test_agent_audit_log_records_tool_calls(agent):
    passenger = [p for p in build_passengers() if p.ref == "PAX-1001"][0]
    before = len(agent.registry.audit_log)
    agent.recover(passenger, "CANCELLED")
    after = agent.registry.audit_log[before:]
    assert any(c.tool == "rebook" and c.allowed for c in after)
    assert any(c.tool == "find_alternates" and c.allowed for c in after)


def test_agent_trace_is_json_serialisable(agent):
    import json

    passenger = [p for p in build_passengers() if p.ref == "PAX-1001"][0]
    plan = agent.recover(passenger, "CANCELLED")
    json.dumps(plan.trace)  # must not raise
