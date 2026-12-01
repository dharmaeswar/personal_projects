"""Tests for sensitive-data detectors."""

from dlp.detectors import find_all, shannon_entropy

CARD = "4111 1111 1111 1111"  # standard test number, passes Luhn


def test_valid_credit_card_found_with_high_confidence():
    findings = find_all(f"paid with credit card {CARD} today")
    cards = [f for f in findings if f.detector == "credit_card"]
    assert len(cards) == 1
    assert cards[0].confidence >= 0.9
    assert cards[0].kind == "payment_card"
    assert "4111" not in cards[0].masked_value  # raw value never kept


def test_invalid_luhn_card_gets_low_confidence():
    findings = find_all("card 4111 1111 1111 1112 on file")
    cards = [f for f in findings if f.detector == "credit_card"]
    assert len(cards) == 1
    assert cards[0].confidence < 0.5


def test_ssn_found_and_bad_area_skipped():
    found = find_all("SSN 123-45-6789 on the form")
    assert any(f.detector == "ssn" for f in found)
    skipped = find_all("SSN 900-45-6789 on the form")
    assert not any(f.detector == "ssn" for f in skipped)
    skipped2 = find_all("SSN 666-45-6789 on the form")
    assert not any(f.detector == "ssn" for f in skipped2)


def test_api_keys_found():
    found = find_all("key is sk-abcdefghij1234567890 for staging")
    assert any(f.detector == "api_key" for f in found)
    found2 = find_all('api_key = "AKIAIOSFODNN7EXAMPLE"')
    assert any(f.detector == "api_key" for f in found2)


def test_api_key_assignment_masks_secret_only():
    found = find_all('api_key = "supersecretvalue12345"')
    hits = [f for f in found if f.detector == "api_key_assignment"]
    assert len(hits) == 1
    assert "supersecretvalue" not in hits[0].masked_value


def test_mrn_and_email_and_phone():
    text = "MRN 1234567, contact jane.doe@example.com or 716-907-5982"
    found = find_all(text)
    kinds = {f.detector for f in found}
    assert {"mrn", "email", "us_phone"} <= kinds


def test_clean_text_has_no_findings():
    assert find_all("Launch notes: the dashboard ships Monday.") == []


def test_masking_keeps_only_last_four():
    findings = find_all(f"card {CARD}")
    assert findings[0].masked_value.endswith("1111")
    assert findings[0].masked_value.startswith("*")


def test_shannon_entropy_orders_text():
    assert shannon_entropy("aaaaaaaaaa") < shannon_entropy("aB3$xQ9!zK2")
    assert shannon_entropy("") == 0.0


def test_dedupe_keeps_one_finding_per_span():
    # The assignment form and the bare key match the same secret span;
    # dedupe keeps the higher-confidence one and drops the other.
    found = find_all('api_key = "sk-abcdefghij1234567890"')
    spans = {(f.start, f.end) for f in found}
    assert len(found) == len(spans)
    assert any(f.detector == "api_key" for f in found)
