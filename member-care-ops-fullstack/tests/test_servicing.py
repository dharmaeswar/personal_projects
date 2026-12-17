import pytest

from care_ops.servicing import ServicingError, apply_action, investigate

FULL = {
    "issue_type": "missing_deposit",
    "evidence": {"expected_amount": 500, "expected_date": "2026-12-15", "source": "payroll"},
    "age_days": 1,
}


def test_missing_evidence_blocks_actions():
    r = investigate({"issue_type": "card_declined", "evidence": {"merchant": "store"}})
    assert r["missing_evidence"] == ["decline_code", "available_balance"]
    assert r["ready_actions"] == []


def test_ready_actions_in_playbook_order():
    r = investigate(FULL)
    assert r["ready_actions"][0] == "trace_transfer"
    assert r["escalate"] is False


def test_escalates_when_old():
    r = investigate({**FULL, "age_days": 4})
    assert r["escalate"] is True


def test_prior_actions_removed():
    r = investigate({**FULL, "prior_actions": ["trace_transfer"]})
    assert "trace_transfer" not in r["ready_actions"]


def test_apply_action_audit_and_idempotency():
    once = apply_action(FULL, "trace_transfer", "evt-1")
    twice = apply_action(once, "trace_transfer", "evt-1")
    assert once["duplicate"] is False
    assert twice["duplicate"] is True
    assert len(twice["audit"]) == 1


def test_apply_unready_action_rejected():
    with pytest.raises(ServicingError):
        apply_action({"issue_type": "fee_question", "evidence": {}}, "waive_fee_once", "e1")


def test_bad_issue_rejected():
    with pytest.raises(ServicingError):
        investigate({"issue_type": "other"})
