import pytest

from support_automation.governance import (
    AuditLog, ChangeRecord, ChangeStatus, check_workflow_standards,
)


def test_audit_log_chain_verifies():
    log = AuditLog()
    log.record("amy", "ticket.created", {"ticket_id": 1})
    log.record("ben", "ticket.routed", {"ticket_id": 1, "group": "billing-support"})
    assert log.verify_chain() is True
    assert len(log.entries) == 2
    assert log.entries[1].prev_hash == log.entries[0].entry_hash


def test_audit_log_detects_tampering():
    log = AuditLog()
    log.record("amy", "ticket.created", {"ticket_id": 1})
    log.record("ben", "ticket.routed", {"ticket_id": 1})
    log.entries[0].details["ticket_id"] = 999
    assert log.verify_chain() is False


def test_audit_log_detects_deleted_entry():
    log = AuditLog()
    log.record("amy", "ticket.created", {"ticket_id": 1})
    log.record("ben", "ticket.routed", {"ticket_id": 1})
    del log.entries[0]
    assert log.verify_chain() is False


def test_audit_filters():
    log = AuditLog()
    log.record("amy", "ticket.created", {"ticket_id": 1})
    log.record("amy", "ticket.created", {"ticket_id": 2})
    log.record("ben", "ticket.solved", {"ticket_id": 1})
    assert len(log.for_actor("amy")) == 2
    assert len(log.for_action("ticket.solved")) == 1


def test_change_flow_requires_review_then_approval():
    change = ChangeRecord(1, "Raise urgent SLA", "sla-policy", "amy")
    with pytest.raises(ValueError, match="illegal change transition"):
        change.advance(ChangeStatus.APPROVED, "ben")
    change.advance(ChangeStatus.IN_REVIEW, "ben")
    change.advance(ChangeStatus.APPROVED, "ben")
    assert change.reviewed_by == "ben"
    change.advance(ChangeStatus.IMPLEMENTED, "amy")
    assert change.status == ChangeStatus.IMPLEMENTED


def test_change_rejection_is_terminal():
    change = ChangeRecord(2, "Drop routing rule", "routing", "amy")
    change.advance(ChangeStatus.REJECTED, "ben")
    with pytest.raises(ValueError, match="illegal change transition"):
        change.advance(ChangeStatus.IN_REVIEW, "ben")


def test_workflow_standards_flag_missing_owner_sla_audit():
    problems = check_workflow_standards({"steps": ["intake", "route"]})
    assert "workflow has no owner" in problems
    assert "workflow has no SLA policy" in problems
    assert "workflow does not log to the audit log" in problems


def test_workflow_standards_pass_when_complete():
    workflow = {"owner": "platform-support", "sla_policy": "standard",
                "audit_logging": True, "steps": ["intake", "route", "solve"]}
    assert check_workflow_standards(workflow) == []
