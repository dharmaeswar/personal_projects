"""Unit, integration, and regression tests for the contact-center solution.

Run:  python -m pytest tests/ -q
"""

import time

import pytest

from contact_ai.auth import AuthService, AuthError, SESSION_TTL_SECONDS
from contact_ai.enterprise import EnterpriseClient, EnterpriseError
from contact_ai.gcp import (BigQuerySink, CloudLogger, Metrics, IAMError,
                            check_permission, AnalyticsRow)
from contact_ai.intents import classify
from contact_ai.orchestration import build_claims_status_flow
from contact_ai.service import ContactCenterService


# ---------------------------------------------------------------- intents
def test_claims_intent_with_number_extracted():
    result = classify("What is the status of my claim CLM-204118?")
    assert result.intent == "claims_status"
    assert result.confidence >= 0.55
    assert result.parameters["claim_number"] == "CLM-204118"


def test_billing_intent():
    assert classify("How much is my premium this month?").intent == "billing"


def test_coverage_intent():
    assert classify("Does my plan cover physical therapy?").intent == "coverage"


def test_appointment_intent():
    assert classify("I need to schedule an appointment").intent == "appointment"


def test_id_card_intent():
    assert classify("I lost my ID card, I need a new one").intent == "id_card"


def test_pharmacy_intent():
    assert classify("I need a refill on my prescription").intent == "pharmacy"


def test_greeting_intent():
    assert classify("Hello, good morning").intent == "greeting"


def test_gibberish_falls_back():
    result = classify("asdf qwer zxcv")
    assert result.intent == "fallback"
    assert result.confidence < 0.55


def test_empty_message_falls_back():
    assert classify("   ").intent == "fallback"


def test_contested_utterance_does_not_guess():
    # "claim" and "bill" both appear; confidence must stay honest.
    result = classify("my claim and my bill")
    assert result.intent in {"claims_status", "billing", "fallback"}
    if result.intent != "fallback":
        assert result.confidence < 0.95


# ---------------------------------------------------------------- auth
def test_auth_success_issues_session():
    auth = AuthService()
    session = auth.authenticate("M-1002451", "1962-04-17", "4821")
    assert session.member_id == "M-1002451"
    assert session.is_valid()
    assert session.expires_at - session.issued_at == SESSION_TTL_SECONDS


def test_auth_wrong_dob_rejected():
    auth = AuthService()
    with pytest.raises(AuthError) as excinfo:
        auth.authenticate("M-1002451", "1962-04-18", "4821")
    assert "could not verify" in str(excinfo.value)


def test_auth_unknown_member_rejected():
    with pytest.raises(AuthError):
        AuthService().authenticate("M-9999999", "1962-04-17", "4821")


def test_auth_locks_out_after_three_failures():
    auth = AuthService()
    for _ in range(3):
        with pytest.raises(AuthError):
            auth.authenticate("M-1002451", "wrong", "4821")
    with pytest.raises(AuthError, match="locked"):
        auth.authenticate("M-1002451", "1962-04-17", "4821")


def test_auth_expired_session_rejected():
    auth = AuthService()
    session = auth.authenticate("M-1002451", "1962-04-17", "4821")
    # Simulate expiry by checking validity far in the future.
    assert not session.is_valid(now=session.expires_at + 1)
    # An expired session is not verifiable: force expiry in place and check.
    session.expires_at = time.time() - 1
    with pytest.raises(AuthError, match="expired"):
        auth.verify_session(session.token)


def test_auth_member_id_case_insensitive():
    session = AuthService().authenticate("m-1002451", "1962-04-17", "4821")
    assert session.member_id == "M-1002451"


# ---------------------------------------------------------------- enterprise
def test_get_claim_for_own_member():
    claim = EnterpriseClient().get_claim("CLM-204118", "M-1002451")
    assert claim.status == "paid"
    assert claim.paid_amount == 185.00


def test_get_claim_for_other_member_rejected():
    with pytest.raises(EnterpriseError):
        EnterpriseClient().get_claim("CLM-204118", "M-1003778")


def test_get_unknown_claim_rejected():
    with pytest.raises(EnterpriseError):
        EnterpriseClient().get_claim("CLM-000000", "M-1002451")


def test_list_claims_only_own():
    claims = EnterpriseClient().list_claims("M-1002451")
    assert len(claims) == 2
    assert all(c.member_id == "M-1002451" for c in claims)


def test_get_bill_and_deductible():
    bill = EnterpriseClient().get_bill("M-1002451")
    assert bill.premium_due == 42.00
    assert bill.deductible_met == 650.00


def test_coverage_answer_known_topic():
    answer = EnterpriseClient().coverage_answer("physical therapy")
    assert answer is not None and "$25 copay" in answer


def test_coverage_answer_unknown_topic_is_none():
    assert EnterpriseClient().coverage_answer("dental surgery") is None


# ---------------------------------------------------------------- gcp layer
def test_logger_records_structured_json():
    logger = CloudLogger()
    entry = logger.log("ERROR", "turn failed", "trace-1", intent="billing")
    parsed = __import__("json").loads(entry.to_json())
    assert parsed["severity"] == "ERROR"
    assert parsed["labels"]["intent"] == "billing"
    assert len(logger.errors()) == 1


def test_metrics_mean_latency():
    metrics = Metrics()
    metrics.record_latency("turn_latency", 10.0)
    metrics.record_latency("turn_latency", 20.0)
    assert metrics.mean_latency_ms("turn_latency") == 15.0
    assert metrics.mean_latency_ms("missing") is None


def test_bigquery_sink_counts_and_escalation_rate():
    sink = BigQuerySink()
    sink.insert(AnalyticsRow("t1", "billing", 0.9, True, False, 12.0))
    sink.insert(AnalyticsRow("t2", "fallback", 0.2, True, True, 9.0))
    assert sink.intent_counts() == {"billing": 1, "fallback": 1}
    assert sink.escalation_rate() == 0.5
    assert BigQuerySink().escalation_rate() == 0.0


def test_iam_member_cannot_manage_intents():
    with pytest.raises(IAMError):
        check_permission("roles/contactcenter.member", "manage_intents")


def test_iam_agent_can_escalate_admin_can_manage():
    check_permission("roles/contactcenter.agent", "escalate")
    check_permission("roles/contactcenter.admin", "manage_iam")


# ---------------------------------------------------------------- orchestration
def test_claims_flow_happy_path():
    flow = build_claims_status_flow()
    reply, done = flow.advance("CLM-204118", EnterpriseClient(), "M-1002451")
    assert done
    assert "paid" in reply
    assert "$185.00" in reply


def test_claims_flow_bad_number_asks_again():
    flow = build_claims_status_flow()
    reply, done = flow.advance("hello", EnterpriseClient(), "M-1002451")
    assert not done
    assert "CLM-" in reply


def test_claims_flow_other_members_claim_rejected_then_recovers():
    flow = build_claims_status_flow()
    reply, done = flow.advance("CLM-204330", EnterpriseClient(), "M-1002451")
    assert not done  # wrong member: stay on the step
    reply, done = flow.advance("CLM-204207", EnterpriseClient(), "M-1002451")
    assert done
    assert "in review" in reply


def test_claims_flow_denied_claim_points_to_appeal():
    flow = build_claims_status_flow()
    reply, done = flow.advance("CLM-204402", EnterpriseClient(), "M-1005120")
    assert done
    assert "denied" in reply and "appeal" in reply


# ---------------------------------------------------------------- service
def _authed_service():
    service = ContactCenterService()
    session = service.auth.authenticate("M-1002451", "1962-04-17", "4821")
    return service, session


def test_service_requires_auth_for_protected_intent():
    service = ContactCenterService()
    result = service.handle_turn("What is the status of my claim?")
    assert not result.authenticated
    assert "verify your identity" in result.reply


def test_service_full_claim_conversation():
    service, session = _authed_service()
    first = service.handle_turn("What is the status of my claim?",
                                session.token)
    assert "claim number" in first.reply
    second = service.handle_turn("CLM-204207", session.token)
    assert "in review" in second.reply
    assert second.intent == "claims_status"


def test_service_claim_number_in_first_message():
    service, session = _authed_service()
    result = service.handle_turn(
        "What is the status of claim CLM-204118?", session.token)
    assert "paid" in result.reply


def test_service_billing_reports_premium_and_deductible():
    service, session = _authed_service()
    result = service.handle_turn("How much is my premium?", session.token)
    assert "$42.00" in result.reply
    assert "deductible" in result.reply


def test_service_coverage_answers_from_handbook():
    service, session = _authed_service()
    result = service.handle_turn("Is physical therapy covered?",
                                 session.token)
    assert "$25 copay" in result.reply


def test_service_fallback_escalates_and_logs_analytics():
    service, session = _authed_service()
    result = service.handle_turn("asdf qwer zxcv", session.token)
    assert result.escalated
    assert result.intent == "fallback"
    assert len(service.analytics.rows) == 1
    assert service.analytics.rows[0].escalated is True


def test_service_agent_request_hands_off():
    service, session = _authed_service()
    result = service.handle_turn("Let me talk to an agent please",
                                 session.token)
    assert result.escalated
    assert "representative" in result.reply


def test_service_greeting_needs_no_auth():
    service = ContactCenterService()
    result = service.handle_turn("Hello")
    assert result.intent == "greeting"
    assert not result.escalated


def test_service_records_latency_and_intent_metrics():
    service, session = _authed_service()
    service.handle_turn("Hello", session.token)
    service.handle_turn("How much is my premium?", session.token)
    assert service.metrics.counters.get("intent.greeting") == 1
    assert service.metrics.mean_latency_ms("turn_latency") is not None
    assert len(service.analytics.rows) == 2
