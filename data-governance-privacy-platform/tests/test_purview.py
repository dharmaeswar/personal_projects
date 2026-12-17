"""Tests for Purview-style sensitivity labeling + DLP policy checks."""
import pytest

from governance.purview import (
    ALLOW, AUDIT, BLOCK, CONFIDENTIAL, GENERAL, HIGHLY_CONFIDENTIAL,
    PUBLIC, WARN, LabelStore,
)


def store_with(body, doc_id="D1"):
    s = LabelStore()
    s.add(doc_id, "doc", body)
    return s


def test_card_auto_labels_highly_confidential():
    s = store_with("pay with 4111 1111 1111 1111 today")
    doc = s.scan("D1")
    assert doc.label == HIGHLY_CONFIDENTIAL
    assert [f.sit for f in doc.findings] == ["credit-card"]


def test_luhn_invalid_card_not_flagged():
    s = store_with("order 4111 1111 1111 1112 shipped")
    doc = s.scan("D1")
    assert doc.label == PUBLIC
    assert doc.findings == []


def test_ssn_auto_labels_highly_confidential():
    s = store_with("ssn 123-45-6789 on file")
    assert s.scan("D1").label == HIGHLY_CONFIDENTIAL


def test_invalid_ssn_area_not_flagged():
    s = store_with("code 666-45-6789 here")
    assert s.scan("D1").label == PUBLIC


def test_credential_auto_labels_highly_confidential():
    s = store_with("key sk-abcdefgh12345678 rotate weekly")
    doc = s.scan("D1")
    assert doc.label == HIGHLY_CONFIDENTIAL
    assert doc.findings[0].sit == "credential"


def test_email_labels_confidential():
    s = store_with("contact jane.doe@example.com for details")
    assert s.scan("D1").label == CONFIDENTIAL


def test_internal_marking_labels_general():
    s = store_with("Internal only: roadmap draft for next quarter.")
    assert s.scan("D1").label == GENERAL


def test_clean_document_stays_public():
    s = store_with("The cafeteria menu changes on Monday.")
    assert s.scan("D1").label == PUBLIC


def test_strongest_sit_wins():
    s = store_with("mail jane@example.com, card 4111 1111 1111 1111")
    doc = s.scan("D1")
    assert doc.label == HIGHLY_CONFIDENTIAL
    assert {f.sit for f in doc.findings} == {"email", "credit-card"}


def test_evidence_is_masked_never_raw():
    s = store_with("card 4111 1111 1111 1111 and ssn 123-45-6789")
    doc = s.scan("D1")
    for f in doc.findings:
        assert "4111" not in f.evidence
        assert "123-45" not in f.evidence
        assert "*" in f.evidence


def test_scan_never_downgrades_existing_label():
    s = store_with("nothing sensitive here")
    s.set_label("D1", CONFIDENTIAL)
    assert s.scan("D1").label == CONFIDENTIAL


def test_downgrade_without_justification_rejected():
    s = store_with("card 4111 1111 1111 1111")
    s.scan("D1")
    with pytest.raises(ValueError):
        s.set_label("D1", GENERAL)


def test_downgrade_with_justification_audited():
    s = store_with("card 4111 1111 1111 1111")
    s.scan("D1")
    s.set_label("D1", GENERAL, justification="test card, synthetic data")
    assert s.documents["D1"].label == GENERAL
    downgrades = [a for a in s.audit if a["event"] == "downgrade"]
    assert downgrades and "synthetic" in downgrades[0]["justification"]


def test_unknown_label_rejected():
    s = store_with("hello")
    with pytest.raises(ValueError):
        s.set_label("D1", "Top Secret")


def test_dlp_blocks_highly_confidential_external_share_and_export():
    s = store_with("ssn 123-45-6789")
    s.scan("D1")
    assert s.check_share("D1", "share-external").action == BLOCK
    assert s.check_share("D1", "export").action == BLOCK
    assert s.check_share("D1", "share-internal").action == ALLOW


def test_dlp_warns_confidential_external_until_justified():
    s = store_with("contact jane.doe@example.com")
    s.scan("D1")
    assert s.check_share("D1", "share-external").action == WARN
    ok = s.check_share("D1", "share-external", justification="vendor onboarding")
    assert ok.action == ALLOW
    assert ok.rule == "dlp:confidential-external-override"


def test_dlp_audits_sensitive_print_allows_public():
    s = LabelStore()
    s.add("A", "a", "mail jane@example.com")
    s.add("B", "b", "public announcement")
    s.scan_all()
    assert s.check_share("A", "print").action == AUDIT
    assert s.check_share("B", "share-external").action == ALLOW
    assert s.label_counts()[CONFIDENTIAL] == 1
    assert s.label_counts()[PUBLIC] == 1
    assert any(a["event"] == "dlp-check" for a in s.audit)
