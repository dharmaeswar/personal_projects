"""Tests for ordered policy rules."""

from dlp.policy import Policy, Rule, redact_body
from dlp.detectors import Finding


def _kinds(*names):
    return set(names)


def test_restricted_upload_blocked():
    decision = Policy().evaluate(label="restricted", direction="upload",
                                 kinds=_kinds("payment_card"), path="/upload/x")
    assert decision.action == "BLOCK"
    assert decision.rule_name == "block-restricted-upload"


def test_restricted_download_quarantined():
    decision = Policy().evaluate(label="restricted", direction="download",
                                 kinds=_kinds("health_record"), path="/files/x")
    assert decision.action == "QUARANTINE"
    assert decision.rule_name == "quarantine-restricted-download"


def test_secret_blocked_in_both_directions():
    policy = Policy()
    for direction in ("upload", "download"):
        decision = policy.evaluate(label="confidential", direction=direction,
                                   kinds=_kinds("secret"), path="/x")
        assert decision.action == "BLOCK"
        assert decision.rule_name == "block-secrets-any-direction"


def test_confidential_redacted():
    decision = Policy().evaluate(label="confidential", direction="download",
                                 kinds=_kinds("personal"), path="/files/x")
    assert decision.action == "REDACT"


def test_internal_logged_only():
    decision = Policy().evaluate(label="internal", direction="upload",
                                 kinds=_kinds("personal"), path="/upload/x")
    assert decision.action == "LOG_ONLY"


def test_public_allowed():
    decision = Policy().evaluate(label="public", direction="download",
                                 kinds=set(), path="/blog/x")
    assert decision.action == "ALLOW"


def test_first_match_wins():
    policy = Policy(rules=[
        Rule("deny-all-uploads", "BLOCK", directions=("upload",)),
        Rule("allow-all", "ALLOW"),
    ])
    decision = policy.evaluate(label="public", direction="upload",
                               kinds=set(), path="/x")
    assert decision.action == "BLOCK"
    assert decision.rule_name == "deny-all-uploads"


def test_path_pattern_scopes_rule():
    policy = Policy(rules=[
        Rule("block-hr-uploads", "BLOCK", directions=("upload",),
             path_pattern=r"^/hr/"),
        Rule("allow-all", "ALLOW"),
    ])
    hr = policy.evaluate(label="public", direction="upload",
                         kinds=set(), path="/hr/docs")
    assert hr.action == "BLOCK"
    other = policy.evaluate(label="public", direction="upload",
                            kinds=set(), path="/blog/docs")
    assert other.action == "ALLOW"


def test_redact_body_replaces_spans():
    findings = [Finding("credit_card", "payment_card", 10, 29, 0.95,
                        "***************1111")]
    body = "card is 4111 1111 1111 1111 here"
    redacted = redact_body(body, findings)
    assert "4111" not in redacted
    assert "[REDACTED:payment_card]" in redacted
    assert redacted.startswith("card is ")


def test_unknown_action_rejected():
    try:
        Rule("bad", "EXPLODE")
    except ValueError:
        return
    raise AssertionError("unknown action was accepted")
