"""Tests for data governance and Data Lifecycle Management."""

from datetime import date

import pytest

from fabric_hedis.governance import (
    DataStandard, GovernanceRegistry, RETENTION_DAYS)


def test_not_null_standard_flags_missing():
    std = DataStandard("silver_claims", "member_id", "not_null")
    assert std.check("M001") is None
    assert std.check(None) is not None
    assert std.check("") is not None


def test_allowed_values_standard():
    std = DataStandard("silver_claims", "status", "allowed_values",
                       {"paid", "denied", "pending"})
    assert std.check("paid") is None
    assert "not in" in std.check("mystery")


def test_range_standard():
    std = DataStandard("silver_claims", "paid_amount", "range", [0, 100000])
    assert std.check(250) is None
    assert std.check(-5) is not None
    assert std.check(None) is not None


def test_pattern_standard():
    std = DataStandard("silver_members", "member_id", "pattern", r"M\d{3}")
    assert std.check("M042") is None
    assert std.check("X042") is not None


def test_validate_row_reports_only_matching_table():
    reg = GovernanceRegistry()
    reg.add_standard(DataStandard("silver_claims", "member_id", "not_null"))
    reg.add_standard(DataStandard("silver_members", "member_id", "not_null"))
    assert reg.validate_row("silver_claims", {"member_id": None}) != []
    assert reg.validate_row("silver_claims", {"member_id": "M001"}) == []
    assert reg.validate_row("silver_members", {"member_id": "M001"}) == []


def test_steward_assignment():
    reg = GovernanceRegistry()
    reg.assign_steward("silver_claims", "data steward A")
    assert reg.steward_for("silver_claims") == "data steward A"
    assert reg.steward_for("gold_hedis_monthly") is None


def test_retention_due_by_layer():
    reg = GovernanceRegistry()
    assert RETENTION_DAYS["bronze"] == 90
    assert reg.retention_due("bronze", date(2026, 1, 1), date(2026, 4, 2))
    assert not reg.retention_due("bronze", date(2026, 1, 1),
                                 date(2026, 3, 31))
    assert not reg.retention_due("gold", date(2026, 1, 1), date(2026, 4, 2))
    with pytest.raises(ValueError):
        reg.retention_due("platinum", date(2026, 1, 1), date(2026, 4, 2))


def test_change_control_requires_approval():
    reg = GovernanceRegistry()
    reg.propose_change("CHG-1", "raise bronze retention to 120 days",
                       "engineer")
    with pytest.raises(ValueError):
        reg.apply_change("CHG-1", "engineer")
    reg.approve_change("CHG-1", "steward")
    reg.apply_change("CHG-1", "engineer")
    assert reg.changes["CHG-1"]["status"] == "applied"
    with pytest.raises(KeyError):
        reg.approve_change("CHG-9", "steward")


def test_audit_trail_records_every_action():
    reg = GovernanceRegistry()
    reg.add_standard(DataStandard("t", "c", "not_null"), actor="alice")
    reg.assign_steward("t", "bob", actor="alice")
    assert len(reg.audit_trail()) == 2
    assert len(reg.audit_trail("assign_steward")) == 1
    assert reg.audit_trail()[0]["actor"] == "alice"
