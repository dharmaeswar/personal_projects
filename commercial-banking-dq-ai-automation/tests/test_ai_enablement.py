"""Tests for AI enablement guardrails for banking engineers."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cb_dq_ai import ai_enablement as ae


def test_approved_template_is_highest_approved_version():
    registry = ae.default_registry()
    assert registry.approved("api-endpoint").version == 2


def test_unapproved_template_cannot_be_used():
    registry = ae.default_registry()
    with pytest.raises(KeyError):
        registry.approved("code-review")


def test_duplicate_template_version_rejected():
    registry = ae.default_registry()
    with pytest.raises(ValueError):
        registry.register(ae.PromptTemplate("api-endpoint", 2, "x", True))


def test_render_fills_values_and_mentions_no_customer_data():
    text = ae.default_registry().render(
        "api-endpoint", language="Python", resource="loan summary")
    assert "Python" in text and "customer data" in text


def test_clean_suggestion_with_tests_approved():
    verdict = ae.evaluate_suggestion("return sum(rows)", has_tests=True)
    assert verdict.decision == "APPROVE"
    assert verdict.requires_human_approval is False


def test_hardcoded_secret_blocked():
    verdict = ae.evaluate_suggestion("api_key = 'abc123'", has_tests=True)
    assert verdict.decision == "BLOCK"
    assert "hardcoded secret" in verdict.findings


def test_ssn_like_number_blocked():
    verdict = ae.evaluate_suggestion("borrower 123-45-6789", has_tests=True)
    assert verdict.decision == "BLOCK"


def test_string_built_sql_blocked():
    verdict = ae.evaluate_suggestion(
        "q = \"SELECT * FROM loans WHERE id='\" + loan_id", has_tests=True)
    assert verdict.decision == "BLOCK"
    assert "string-built SQL" in verdict.findings


def test_missing_tests_needs_review():
    verdict = ae.evaluate_suggestion("return 1", has_tests=False)
    assert verdict.decision == "NEEDS_REVIEW"
    assert any("no tests" in f for f in verdict.findings)


def test_sensitive_domain_requires_human_approval():
    verdict = ae.evaluate_suggestion(
        "return amount", has_tests=True, domain="payment posting")
    assert verdict.decision == "NEEDS_REVIEW"
    assert verdict.requires_human_approval is True


def test_adoption_metrics_rates():
    metrics = ae.adoption_metrics([
        {"team": "lending", "decision": "APPROVE", "accepted": True},
        {"team": "lending", "decision": "BLOCK", "accepted": False},
        {"team": "cards", "decision": "APPROVE", "accepted": True},
    ])
    assert metrics["lending"]["acceptance_rate"] == 0.5
    assert metrics["lending"]["block_rate"] == 0.5
    assert metrics["cards"]["acceptance_rate"] == 1.0


def test_audit_log_chain_verifies_and_tamper_fails():
    log = ae.AuditLog()
    log.append("a", "evaluate", "APPROVE")
    log.append("a", "evaluate", "BLOCK")
    assert log.verify() is True
    log.entries[0]["detail"] = "BLOCK"
    assert log.verify() is False


def test_demo_end_to_end():
    result = ae.demo()
    assert result["clean"] == "APPROVE"
    assert result["risky"] == "BLOCK"
    assert result["audit_ok"] is True
