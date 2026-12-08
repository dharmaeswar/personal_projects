import pytest

from rhel_ops.backup import (
    BackupPolicy, BackupState, verify_backup, backup_report,
)
from rhel_ops.incidents import Record, RecordStore


def policy():
    return BackupPolicy("daily-ebs-snapshots", 24, 24, 30)


def test_good_backup_state_passes():
    rows = verify_backup(policy(), BackupState("h-1", 5.0, 12.0, 7))
    assert all(ok for _, ok, _ in rows)


def test_stale_backup_fails_rpo():
    rows = verify_backup(policy(), BackupState("h-1", 30.0, 12.0, 7))
    bad = [name for name, ok, _ in rows if not ok]
    assert bad == ["last-backup-inside-rpo"]


def test_overdue_restore_test_fails():
    rows = verify_backup(policy(), BackupState("h-1", 5.0, 45.0, 7))
    bad = [name for name, ok, _ in rows if not ok]
    assert bad == ["restore-test-current"]


def test_too_few_snapshots_fails():
    rows = verify_backup(policy(), BackupState("h-1", 5.0, 12.0, 1))
    bad = [name for name, ok, _ in rows if not ok]
    assert bad == ["snapshots-retained"]


def test_interval_longer_than_rpo_fails_schedule():
    loose = BackupPolicy("weekly", 168, 24, 30)
    rows = verify_backup(loose, BackupState("h-1", 5.0, 12.0, 7))
    bad = [name for name, ok, _ in rows if not ok]
    assert bad == ["snapshot-schedule-present"]


def test_backup_report_counts():
    states = [BackupState("h-1", 5.0, 12.0, 7),
              BackupState("h-2", 30.0, 12.0, 7)]
    report = backup_report(policy(), states)
    assert report["hosts"] == 2
    assert report["compliant"] == 1
    assert report["non_compliant"] == 1
    assert report["per_host"]["h-2"]["failed_checks"] == [
        "last-backup-inside-rpo"]


def test_bad_policy_rejected():
    with pytest.raises(ValueError):
        BackupPolicy("bad", 0, 24, 30)


def test_incident_happy_path():
    rec = Record("INC-1", "incident", "P2", "High CPU")
    assert rec.sla_due_hour == 8.0
    rec.transition("in_progress").transition("resolved").transition("closed")
    assert rec.state == "closed"


def test_illegal_incident_transition():
    rec = Record("INC-2", "incident", "P1", "Outage")
    with pytest.raises(ValueError, match="illegal incident transition"):
        rec.transition("closed")


def test_change_flow():
    rec = Record("CHG-1", "change", "P3", "Patch prod fleet")
    rec.transition("approved").transition("in_progress")
    rec.transition("implemented").transition("closed")
    assert rec.state == "closed"


def test_change_rejected_is_terminal():
    rec = Record("CHG-2", "change", "P3", "Risky change")
    rec.transition("rejected")
    with pytest.raises(ValueError, match="illegal change transition"):
        rec.transition("approved")


def test_problem_flow_and_sla():
    rec = Record("PRB-1", "problem", "P2", "Recurring disk errors",
                 created_hour=10.0)
    assert rec.sla_due_hour == 130.0
    assert not rec.sla_breached(100.0)
    assert rec.sla_breached(200.0)


def test_closed_record_never_breaches():
    rec = Record("INC-3", "incident", "P1", "Outage", created_hour=0.0)
    rec.transition("in_progress").transition("resolved").transition("closed")
    assert not rec.sla_breached(999.0)


def test_cmdb_update_requires_text():
    rec = Record("INC-4", "incident", "P3", "Minor")
    with pytest.raises(ValueError):
        rec.add_cmdb_update("")
    rec.add_cmdb_update("h-1: alert linked")
    assert rec.cmdb_updates == ["h-1: alert linked"]


def test_store_duplicate_and_breach_listing():
    store = RecordStore()
    store.add(Record("INC-5", "incident", "P1", "Outage", created_hour=0.0))
    with pytest.raises(ValueError, match="duplicate record"):
        store.add(Record("INC-5", "incident", "P1", "Outage"))
    with pytest.raises(KeyError):
        store.get("INC-404")
    assert len(store.open_records()) == 1
    assert len(store.breached(now_hour=10.0)) == 1
    assert store.count() == 1
