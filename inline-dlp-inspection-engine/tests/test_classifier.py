"""Tests for document classification."""

from dlp.classifier import classify

CARD = "4111 1111 1111 1111"


def test_clean_text_is_public():
    result = classify("Launch notes: the new dashboard ships Monday.")
    assert result.label == "public"
    assert result.score < 0.25
    assert result.findings == []


def test_card_document_is_restricted():
    result = classify(
        f"Expense report. Paid with credit card {CARD}. "
        "Card number is on file for reimbursement.")
    assert result.label == "restricted"
    assert result.score >= 0.75
    assert any(f.detector == "credit_card" for f in result.findings)


def test_health_keywords_raise_label():
    result = classify(
        "Patient summary. Diagnosis and treatment plan attached. "
        "Medical record for the care team, prescription renewed.")
    assert result.label in ("confidential", "restricted")
    assert any("health" in r for r in result.reasons)


def test_contact_only_is_internal():
    result = classify("Reach jane.doe@example.com or 716-907-5982.")
    assert result.label == "internal"
    assert result.score < 0.5


def test_secret_alone_is_confidential_or_higher():
    result = classify('Deploy config. api_key = "sk-abcdefghij1234567890".')
    assert result.label in ("confidential", "restricted")


def test_score_stays_in_bounds():
    text = ("credit card " + CARD + " password api key secret key " * 5
            + "patient diagnosis medical record " * 5)
    result = classify(text)
    assert 0.0 <= result.score <= 1.0


def test_reasons_name_the_evidence():
    result = classify(f"Trade secret memo. Card {CARD} inside.")
    assert result.reasons
    assert any("credit_card" in r for r in result.reasons)


def test_empty_text_is_public():
    result = classify("")
    assert result.label == "public"
    assert result.score == 0.0
