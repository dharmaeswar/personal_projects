"""Tests for the contact-center copilot: routing, drafts, summary, evaluation."""

import pytest

from airlineops.classifier import MessageClassifier
from airlineops.contact_center import (CONTACT_DOCS, ContactCenterCopilot,
                                       ContactMessage)
from airlineops.data import (LABELLED_MESSAGES, build_passengers,
                             build_schedule)


@pytest.fixture(scope="module")
def copilot():
    classifier = MessageClassifier().fit(LABELLED_MESSAGES)
    return ContactCenterCopilot(build_schedule(), classifier)


@pytest.fixture(scope="module")
def passengers():
    return {p.ref: p for p in build_passengers()}


def test_route_rebook_to_rebooking_queue(copilot):
    decision = copilot.route(ContactMessage(
        "chat", "My flight was cancelled and I need to get to New York tonight, please help me rebook."))
    assert decision.queue == "REBOOKING"
    assert decision.intent == "rebook"
    assert not decision.handoff_to_human


def test_route_refund_to_refunds_queue(copilot):
    decision = copilot.route(ContactMessage(
        "voice", "I would like a refund for my cancelled flight please."))
    assert decision.queue == "REFUNDS"
    assert decision.intent == "refund"


def test_route_information_to_status_queue(copilot):
    decision = copilot.route(ContactMessage(
        "chat", "How long is the delay? I just want information about my flight status."))
    assert decision.queue == "STATUS_INFO"
    assert decision.intent == "information"


def test_frustrated_complaint_escalates_to_human(copilot):
    decision = copilot.route(ContactMessage(
        "voice", "This is so frustrating, I am stuck at the airport and nobody is telling us anything."))
    assert decision.queue == "COMPLAINTS"
    assert decision.handoff_to_human
    assert "human" in decision.reason.lower()


def test_unknown_channel_rejected(copilot):
    with pytest.raises(ValueError):
        copilot.route(ContactMessage("sms", "hello"))


def test_draft_rebook_names_real_alternate_flight(copilot, passengers):
    passenger = passengers["PAX-1001"]
    draft = copilot.draft_assist(ContactMessage(
        "chat", "My flight was cancelled and I need to get to New York tonight, please help me rebook.",
        passenger.ref, passenger.name), passenger)
    assert "DL1188" in draft.text  # next JFK flight with free seats
    assert "DL1042" in draft.text
    assert draft.policy_hits  # grounded in retrieved policy
    assert not draft.guardrail_blocked


def test_draft_cites_policy_and_prompt_lists_it(copilot, passengers):
    passenger = passengers["PAX-1003"]
    draft = copilot.draft_assist(ContactMessage(
        "chat", "How long is the delay? I just want information about my flight status.",
        passenger.ref, passenger.name), passenger)
    assert any(hit in draft.text for hit in draft.policy_hits)
    assert "Policy:" in draft.prompt
    assert "DL0917" in draft.text


def test_draft_refund_is_recorded_not_promised(copilot, passengers):
    passenger = passengers["PAX-1004"]
    draft = copilot.draft_assist(ContactMessage(
        "voice", "I would like a refund for my cancelled flight please.",
        passenger.ref, passenger.name), passenger)
    assert "recorded" in draft.text
    assert "7 days" in draft.text


def test_draft_with_leaked_booking_ref_is_blocked(copilot, passengers):
    passenger = passengers["PAX-1001"]
    draft = copilot.draft_assist(ContactMessage(
        "chat", "My flight was cancelled and I need to get to New York tonight, please help me rebook.",
        passenger.ref, passenger.name), passenger)
    # Tamper the draft the way a bad model output could: another passenger's ref.
    from airlineops.contact_center import AssistDraft
    leaked = AssistDraft(text=draft.text + " Your ref is ABC123.",
                         prompt=draft.prompt, policy_hits=draft.policy_hits)
    evaluation = copilot.evaluate_draft(leaked, passenger)
    assert not evaluation.guardrail_pass
    assert evaluation.verdict == "FAIL"


def test_good_draft_passes_evaluation(copilot, passengers):
    passenger = passengers["PAX-1001"]
    draft = copilot.draft_assist(ContactMessage(
        "chat", "My flight was cancelled and I need to get to New York tonight, please help me rebook.",
        passenger.ref, passenger.name), passenger)
    evaluation = copilot.evaluate_draft(draft, passenger)
    assert evaluation.grounded
    assert evaluation.policy_cited
    assert evaluation.guardrail_pass
    assert evaluation.overall == 1.0
    assert evaluation.verdict == "PASS"


def test_ungrounded_draft_fails_evaluation(copilot, passengers):
    passenger = passengers["PAX-1001"]
    from airlineops.contact_center import AssistDraft
    fake = AssistDraft(
        text="Hi A. Rivera, you are rebooked on DL9999 departing soon. [POL-001]",
        prompt="", policy_hits=["POL-001"])
    evaluation = copilot.evaluate_draft(fake, passenger)
    assert not evaluation.grounded
    assert evaluation.verdict == "FAIL"


def test_summary_captures_issue_action_outcome(copilot, passengers):
    passenger = passengers["PAX-1002"]
    conversation = [
        ("passenger", "This is so frustrating, I have a meeting tomorrow morning and now I am stuck."),
        ("agent", "I am sorry. Let me check your options."),
    ]
    message = ContactMessage("voice", conversation[0][1], passenger.ref, passenger.name)
    summary = copilot.summarize(conversation, message, passenger,
                                action="escalated to human agent",
                                outcome="passenger awaiting callback")
    assert summary.turns == 2
    assert summary.intent == "complaint"
    assert summary.handoff_to_human
    assert "frustrating" in summary.issue
    assert summary.action == "escalated to human agent"
    assert summary.outcome == "passenger awaiting callback"


def test_contact_docs_in_knowledge_store(copilot):
    assert len(copilot.store) == len(CONTACT_DOCS) + 6  # 6 ops policy docs
    hits = copilot.store.search("verify passenger identity before sharing booking details", top_k=1)
    assert hits and hits[0].doc_id == "CH-001"
