"""Tests for data_platform.lifecycle: retention, stewardship, audit,
change control, and the combined lifecycle report."""
import pytest

from data_platform.lifecycle import (
    AuditLog,
    ChangeControl,
    RetentionPolicy,
    Stewardship,
    lifecycle_report,
    retention_action,
)


def _setup():
    stewards = Stewardship()
    stewards.assign("commercial_sales", "a.chen")
    audit = AuditLog()
    control = ChangeControl(stewards, audit)
    return stewards, audit, control


# ------------------------------------------------------------------ retention
def test_retention_retain_archive_delete():
    policy = RetentionPolicy("sales", retain_days=2555, archive_after_days=365)
    assert retention_action(policy, 100) == "retain"
    assert retention_action(policy, 400) == "archive"
    assert retention_action(policy, 2555) == "delete_candidate"
    assert retention_action(policy, 3000) == "delete_candidate"


def test_retention_no_archive_window_never_archives():
    policy = RetentionPolicy("sales", retain_days=365)
    assert retention_action(policy, 364) == "retain"
    assert retention_action(policy, 365) == "delete_candidate"


def test_retention_legal_hold_blocks_archive_and_delete():
    policy = RetentionPolicy("sales", retain_days=365, archive_after_days=90,
                             legal_hold=True)
    assert retention_action(policy, 400) == "held"
    assert retention_action(policy, 5000) == "held"


def test_retention_bad_policy_rejected():
    with pytest.raises(ValueError):
        RetentionPolicy("sales", retain_days=0)
    with pytest.raises(ValueError):
        RetentionPolicy("sales", retain_days=365, archive_after_days=365)
    with pytest.raises(ValueError):
        RetentionPolicy("sales", retain_days=365, archive_after_days=400)


def test_retention_negative_age_rejected():
    policy = RetentionPolicy("sales", retain_days=365)
    with pytest.raises(ValueError):
        retention_action(policy, -1)


# --------------------------------------------------------------- stewardship
def test_steward_assign_and_lookup():
    stewards = Stewardship()
    assert stewards.steward("sales") is None
    stewards.assign("sales", "a.chen")
    assert stewards.steward("sales") == "a.chen"
    assert stewards.can_approve("sales", "a.chen") is True
    assert stewards.can_approve("sales", "b.lee") is False
    assert stewards.can_approve("unknown", "a.chen") is False


def test_steward_blank_name_rejected():
    with pytest.raises(ValueError):
        Stewardship().assign("sales", "   ")


# ------------------------------------------------------------------ audit log
def test_audit_log_append_only_and_sequenced():
    audit = AuditLog()
    first = audit.record("a.chen", "retention_review", "sales")
    second = audit.record("b.lee", "change_applied", "sales", "CHG-1")
    assert (first.seq, second.seq) == (1, 2)
    assert len(audit) == 2
    assert audit.entries("sales") == [first, second]
    assert audit.entries("other") == []
    assert first.timestamp <= second.timestamp
    assert second.detail == "CHG-1"


# -------------------------------------------------------------- change control
def test_change_full_lifecycle_propose_approve_apply():
    _, audit, control = _setup()
    change = control.propose("CHG-1", "commercial_sales",
                             "Add channel column", "b.lee")
    assert change.state == "proposed"
    control.approve("CHG-1", "a.chen")
    assert control.get("CHG-1").state == "approved"
    assert control.get("CHG-1").decided_by == "a.chen"
    control.apply("CHG-1", "b.lee")
    assert control.get("CHG-1").state == "applied"
    actions = [e.action for e in audit.entries("commercial_sales")]
    assert actions == ["change_proposed", "change_approved", "change_applied"]


def test_change_non_steward_cannot_approve_or_reject():
    _, _, control = _setup()
    control.propose("CHG-1", "commercial_sales", "Add channel column", "b.lee")
    with pytest.raises(ValueError):
        control.approve("CHG-1", "b.lee")
    with pytest.raises(ValueError):
        control.reject("CHG-1", "b.lee")
    assert control.get("CHG-1").state == "proposed"


def test_change_reject_blocks_apply():
    _, _, control = _setup()
    control.propose("CHG-1", "commercial_sales", "Drop region column", "b.lee")
    control.reject("CHG-1", "a.chen", reason="region still used by finance")
    assert control.get("CHG-1").state == "rejected"
    with pytest.raises(ValueError):
        control.apply("CHG-1", "b.lee")


def test_change_apply_before_approval_rejected():
    _, _, control = _setup()
    control.propose("CHG-1", "commercial_sales", "Add channel column", "b.lee")
    with pytest.raises(ValueError):
        control.apply("CHG-1", "b.lee")


def test_change_duplicate_and_unknown_rejected():
    _, _, control = _setup()
    control.propose("CHG-1", "commercial_sales", "Add channel column", "b.lee")
    with pytest.raises(ValueError):
        control.propose("CHG-1", "commercial_sales", "Again", "b.lee")
    with pytest.raises(ValueError):
        control.approve("CHG-9", "a.chen")


def test_change_no_steward_means_no_approver():
    stewards = Stewardship()
    control = ChangeControl(stewards)
    control.propose("CHG-1", "orphan_dataset", "Add column", "b.lee")
    with pytest.raises(ValueError):
        control.approve("CHG-1", "a.chen")
    assert control.pending()[0].change_id == "CHG-1"


# ------------------------------------------------------------------- reporting
def test_lifecycle_report_flags_missing_policy():
    stewards, _, control = _setup()
    policies = [RetentionPolicy("commercial_sales", retain_days=2555,
                                archive_after_days=365)]
    report = lifecycle_report(policies, stewards, control,
                              {"commercial_sales": 400,
                               "unowned_staging": 10})
    rows = {r["dataset"]: r for r in report["datasets"]}
    assert rows["commercial_sales"]["retention_action"] == "archive"
    assert rows["commercial_sales"]["steward"] == "a.chen"
    assert rows["unowned_staging"]["retention_action"] == "no_policy"
    assert rows["unowned_staging"]["steward"] is None
    assert report["total_pending_changes"] == 0
    control.propose("CHG-1", "commercial_sales", "Add channel", "b.lee")
    report = lifecycle_report(policies, stewards, control,
                              {"commercial_sales": 400})
    assert report["total_pending_changes"] == 1
    assert report["datasets"][0]["pending_changes"] == 1
