"""Tests for the conversational assistant layer (bank_rag/assistant.py)."""

import pytest

from bank_rag.assistant import ChatSession, _first_sentence


def test_greeting_does_not_call_pipeline():
    session = ChatSession()
    turn = session.ask("Hello")
    assert turn["intent"] == "greeting"
    assert turn["validation"] == "PASS"
    assert turn["citations"] == []
    assert session.turns[0]["intent"] == "greeting"


def test_question_runs_pipeline_with_citations_and_validation():
    session = ChatSession()
    turn = session.ask("What is Northgate Logistics Group's leverage ratio?")
    assert turn["intent"] == "question"
    assert "3.50x" in turn["answer"]
    assert turn["citations"]
    assert turn["validation"] == "PASS"


def test_followup_inherits_borrower_from_previous_turn():
    session = ChatSession()
    session.ask("What is BlueRock Packaging Co's leverage ratio?")
    turn = session.ask("And its interest coverage?")
    assert turn["intent"] == "question"
    assert "2.00x" in turn["answer"]
    assert turn["validation"] == "PASS"


def test_followup_what_about_resolves_borrower():
    session = ChatSession()
    session.ask("What is Summit Ridge Manufacturing's EBITDA margin?")
    turn = session.ask("What about BlueRock?")
    assert "BlueRock" in turn["answer"] or "BlueRock" in turn.get("resolved_question", "")


def test_new_borrower_replaces_last_borrower():
    session = ChatSession()
    session.ask("What is Northgate Logistics Group's leverage ratio?")
    session.ask("What is BlueRock Packaging Co's leverage ratio?")
    turn = session.ask("And its interest coverage?")
    assert "2.00x" in turn["answer"]


def test_account_request_is_refused_without_pipeline():
    session = ChatSession()
    turn = session.ask("What is my account balance?")
    assert turn["intent"] == "guardrail"
    assert "can't look up your account" in turn["answer"]
    assert turn["citations"] == []
    assert session.last_borrower is None


def test_transfer_request_is_refused():
    session = ChatSession()
    turn = session.ask("Transfer $500 to my savings account")
    assert turn["intent"] == "guardrail"


def test_escalation_hands_off_with_transcript_count():
    session = ChatSession()
    session.ask("What is Northgate Logistics Group's leverage ratio?")
    turn = session.ask("Let me talk to a human please")
    assert turn["intent"] == "escalation"
    assert turn["handoff_turns"] == 1
    assert "representative" in turn["answer"]


def test_voice_answer_is_short_spoken_summary():
    session = ChatSession(channel="voice")
    turn = session.ask("Is BlueRock Packaging Co in compliance with its leverage covenant?")
    assert turn["channel"] == "voice"
    assert len(turn["answer"]) <= 200
    assert "in breach" in turn["answer"]
    assert turn["validation"] == "PASS"


def test_voice_and_chat_agree_on_the_facts():
    chat = ChatSession(channel="chat")
    voice = ChatSession(channel="voice")
    question = "What is Northgate Logistics Group's leverage ratio?"
    assert "3.50x" in chat.ask(question)["answer"]
    assert "3.50x" in voice.ask(question)["answer"]


def test_unknown_channel_rejected():
    with pytest.raises(ValueError):
        ChatSession(channel="sms")


def test_session_summary_counts():
    session = ChatSession()
    session.ask("Hello")
    session.ask("What is Northgate Logistics Group's leverage ratio?")
    session.ask("What is my balance?")
    session.ask("Talk to a human")
    stats = session.summary()
    assert stats["turns"] == 4
    assert stats["questions"] == 1
    assert stats["grounded"] == 1
    assert stats["guardrail_refusals"] == 1
    assert stats["escalations"] == 1


def test_first_sentence_helper():
    assert _first_sentence("One. Two. Three.") == "One."
    assert _first_sentence("No stop here") == "No stop here"


def test_unanswerable_question_never_invents_a_figure():
    session = ChatSession()
    turn = session.ask("What is Northgate Logistics Group's cash flow from operations?")
    assert turn["validation"] == "PASS"
    # Cash flow from operations is not in the corpus: the assistant must
    # not invent a figure for it. The pipeline falls back to the closest
    # memo sentence, which contains no number at all.
    assert not any(ch.isdigit() for ch in turn["answer"])
