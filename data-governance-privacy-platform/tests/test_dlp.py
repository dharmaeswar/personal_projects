"""Tests for inline DLP inspection (governance/dlp.py)."""

from governance.dlp import (
    ALLOW,
    BLOCK,
    QUARANTINE,
    REDACT,
    Policy,
    TrafficRequest,
    apply_policy,
    classify_text,
    inspect_traffic,
    luhn_valid,
    redact_text,
    score_payload,
    shannon_entropy,
)

# A Visa test number that passes Luhn; a card-shaped number that fails it.
VALID_CARD = "4111 1111 1111 1111"
INVALID_CARD = "4111 1111 1111 1112"


def test_luhn_valid_card():
    assert luhn_valid(VALID_CARD) is True


def test_luhn_invalid_card():
    assert luhn_valid(INVALID_CARD) is False


def test_luhn_short_number_rejected():
    assert luhn_valid("123456") is False


def test_card_detection_high_confidence_when_luhn_passes():
    findings = classify_text("charge %s to the account" % VALID_CARD)
    assert len(findings) == 1
    assert findings[0].detector == "card-number"
    assert findings[0].category == "payment-card"
    assert findings[0].sensitivity == "restricted"
    assert findings[0].confidence == 0.95


def test_card_shaped_but_bad_luhn_is_low_confidence():
    findings = classify_text("charge %s to the account" % INVALID_CARD)
    assert len(findings) == 1
    assert findings[0].confidence == 0.55


def test_ssn_detection():
    findings = classify_text("employee ssn 123-45-6789 on file")
    assert len(findings) == 1
    assert findings[0].detector == "ssn"
    assert findings[0].category == "government-id"
    assert findings[0].confidence == 0.90


def test_ssn_invalid_area_is_low_confidence():
    findings = classify_text("ssn 900-45-6789 on file")
    assert len(findings) == 1
    assert findings[0].confidence == 0.60


def test_secret_prefix_detection():
    findings = classify_text("key is sk-abcdefgh12345678 in the config")
    assert any(f.detector == "secret-prefix" for f in findings)
    assert all(f.category == "credential" for f in findings if f.detector == "secret-prefix")


def test_high_entropy_token_detected_as_secret():
    # A random-looking 32-char token: high entropy, no known prefix.
    token = "9f2Kd8xQ1zR7vLp4mN6wT3yH5jB8sA"
    findings = classify_text("token=%s" % token)
    assert any(f.detector == "secret-entropy" for f in findings)


def test_low_entropy_long_token_not_flagged():
    # Repeated characters: long, but entropy near zero.
    findings = classify_text("filler " + "a" * 32 + " end")
    assert not any(f.detector == "secret-entropy" for f in findings)


def test_shannon_entropy_known_values():
    assert shannon_entropy("") == 0.0
    assert shannon_entropy("aaaa") == 0.0
    assert abs(shannon_entropy("ab") - 1.0) < 1e-9


def test_health_record_id_detection():
    findings = classify_text("Patient MRN: AB123456, diagnosis pending")
    assert any(f.detector == "health-record-id" for f in findings)
    assert any(f.category == "health-record" for f in findings)


def test_health_keyword_alone_is_low_confidence():
    findings = classify_text("the diagnosis was discussed at the meeting")
    assert len(findings) == 1
    assert findings[0].detector == "health-keyword"
    assert findings[0].confidence == 0.45


def test_trade_secret_keyword_flagged():
    findings = classify_text("this document is proprietary, internal only")
    assert any(f.detector == "trade-secret-keyword" for f in findings)
    assert all(f.category == "trade-secret" for f in findings)


def test_clean_text_has_no_findings():
    assert classify_text("hello world, the quarterly report is ready") == []


def test_empty_payload_has_no_findings():
    assert classify_text("") == []


def test_overlapping_matches_keep_highest_confidence():
    # The email pattern sits inside nothing else; the card and SSN do not
    # overlap here, so both survive. Overlap case: a card-shaped run that
    # is also a long token — the card detector (0.95) must win.
    findings = classify_text("pay %s now" % VALID_CARD)
    assert len(findings) == 1
    assert findings[0].detector == "card-number"


def test_evidence_is_masked():
    findings = classify_text("charge %s please" % VALID_CARD)
    assert VALID_CARD.replace(" ", "") not in findings[0].evidence
    assert findings[0].evidence.endswith("1111")


def test_score_clean_payload():
    score, label = score_payload("nothing sensitive here")
    assert score == 0.0
    assert label == "clean"


def test_score_high_for_valid_card():
    score, label = score_payload("charge %s" % VALID_CARD)
    assert score >= 0.85
    assert label == "high"


def test_redact_replaces_spans():
    text = "charge %s please" % VALID_CARD
    findings = classify_text(text)
    redacted = redact_text(text, findings)
    assert VALID_CARD not in redacted
    assert "[REDACTED:payment-card]" in redacted
    assert redacted.startswith("charge ")


def test_redact_clean_text_unchanged():
    assert redact_text("plain text", []) == "plain text"


def test_policy_blocks_valid_card():
    verdict = apply_policy("charge %s" % VALID_CARD)
    assert verdict.action == BLOCK
    assert verdict.redacted_text is not None
    assert VALID_CARD not in verdict.redacted_text


def test_policy_redacts_instead_of_blocking_weak_card_signal():
    verdict = apply_policy("maybe %s" % INVALID_CARD)
    assert verdict.action == REDACT  # 0.55 confidence < 0.70 block threshold


def test_policy_allows_clean_payload():
    verdict = apply_policy("weekly status update, no attachments")
    assert verdict.action == ALLOW
    assert verdict.findings == []
    assert verdict.score == 0.0


def test_policy_quarantines_trade_secret():
    verdict = apply_policy("Q3 roadmap — proprietary, internal only")
    assert verdict.action == QUARANTINE


def test_policy_redacts_health_record():
    verdict = apply_policy("Patient MRN: AB123456, diagnosis pending")
    assert verdict.action == REDACT


def test_custom_policy_overrides_action():
    strict = Policy(name="strict", category_actions={"contact": BLOCK},
                    default_action=ALLOW, block_threshold=0.70)
    verdict = apply_policy("reach me at a@example.com", policy=strict)
    assert verdict.action == BLOCK


def test_verdict_carries_scan_metrics():
    verdict = apply_policy("charge %s" % VALID_CARD)
    assert verdict.bytes_scanned > 0
    assert verdict.scan_ms >= 0.0
    assert verdict.score >= 0.85


def test_inspect_traffic_summary_counts():
    requests = [
        TrafficRequest("r1", "GET", "/status", "ok"),
        TrafficRequest("r2", "POST", "/pay", "charge %s" % VALID_CARD),
        TrafficRequest("r3", "POST", "/upload", "Q3 roadmap — proprietary, internal only"),
        TrafficRequest("r4", "GET", "/docs", "weekly status update"),
    ]
    verdicts, summary = inspect_traffic(requests)
    assert len(verdicts) == 4
    assert summary.requests == 4
    assert summary.blocked == 1
    assert summary.quarantined == 1
    assert summary.by_action.get(ALLOW) == 2
    assert summary.findings == 3  # 1 card + 2 trade-secret keyword hits
    assert summary.by_category.get("payment-card") == 1
    assert summary.by_category.get("trade-secret") == 2
    assert summary.bytes_scanned > 0
    assert summary.avg_scan_ms >= 0.0
    assert summary.max_scan_ms >= summary.avg_scan_ms
