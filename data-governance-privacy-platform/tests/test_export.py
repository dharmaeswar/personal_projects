"""Tests for subject access/export (GDPR / CCPA right of access)."""

import pytest

from governance.catalog import Catalog, Column, Dataset
from governance.export import process_export


def _catalog() -> Catalog:
    catalog = Catalog()
    catalog.register(Dataset(
        name="members", owner_team="test", system="Snowflake",
        retention_days=365, legal_hold=False,
        columns=[Column("subject_id", "string", sensitivity="internal"),
                 Column("email", "string", sensitivity="confidential"),
                 Column("ssn", "string", sensitivity="restricted")],
        rows=[
            {"subject_id": "SUBJ-1", "email": "a@example.com", "ssn": "123-45-6789"},
            {"subject_id": "SUBJ-2", "email": "b@example.com", "ssn": "234-56-7890"},
            {"subject_id": "SUBJ-1", "email": "a2@example.com", "ssn": "123-45-6789"},
        ],
    ))
    catalog.register(Dataset(
        name="loan_applications", owner_team="test", system="Postgres",
        retention_days=365, legal_hold=True,
        columns=[Column("subject_id", "string", sensitivity="internal"),
                 Column("ssn", "string", sensitivity="restricted")],
        rows=[
            {"subject_id": "SUBJ-1", "ssn": "123-45-6789"},
        ],
    ))
    return catalog


def test_subject_export_returns_only_their_records_in_full():
    report = process_export(_catalog(), "SUBJ-1", requester_role="subject")
    assert report.records_total == 3
    assert report.datasets_with_records == ["loan_applications", "members"]
    members = next(e for e in report.entries if e.dataset == "members")
    assert members.records[0]["email"] == "a@example.com"
    assert members.records[0]["ssn"] == "123-45-6789"
    assert members.masked_fields == 0


def test_export_for_unknown_subject_returns_empty_entries():
    report = process_export(_catalog(), "SUBJ-404", requester_role="subject")
    assert report.records_total == 0
    assert report.datasets_with_records == []
    assert all(e.records_found == 0 for e in report.entries)


def test_held_dataset_is_included_and_flagged_not_blocked():
    report = process_export(_catalog(), "SUBJ-1", requester_role="subject")
    assert report.held_datasets == ["loan_applications"]
    held = next(e for e in report.entries if e.dataset == "loan_applications")
    assert held.records_found == 1
    assert held.held is True


def test_auditor_export_masks_restricted_and_confidential_fields():
    report = process_export(_catalog(), "SUBJ-1", requester_role="auditor")
    members = next(e for e in report.entries if e.dataset == "members")
    row = members.records[0]
    assert row["email"] != "a@example.com"  # confidential: partial mask
    assert row["email"].endswith("com")
    assert row["ssn"] != "123-45-6789"  # restricted: deterministic hash
    assert len(row["ssn"]) == 64
    assert members.masked_fields == 4  # 2 rows x (email + ssn)


def test_privileged_role_sees_full_values():
    report = process_export(_catalog(), "SUBJ-1", requester_role="admin")
    members = next(e for e in report.entries if e.dataset == "members")
    assert members.records[0]["ssn"] == "123-45-6789"
    assert members.masked_fields == 0


def test_unknown_role_is_rejected():
    with pytest.raises(ValueError, match="unknown export role"):
        process_export(_catalog(), "SUBJ-1", requester_role="intern")


def test_auditor_masking_is_deterministic():
    first = process_export(_catalog(), "SUBJ-1", requester_role="auditor")
    second = process_export(_catalog(), "SUBJ-1", requester_role="auditor")
    assert first.as_dict()["entries"] == second.as_dict()["entries"]


def test_audit_record_names_datasets_and_totals():
    report = process_export(_catalog(), "SUBJ-1", requester_role="auditor")
    audit = report.as_dict()["audit"]
    assert audit["subject_id"] == "SUBJ-1"
    assert audit["requester_role"] == "auditor"
    assert audit["datasets_searched"] == ["loan_applications", "members"]
    assert audit["records_total"] == 3
    assert audit["masked_fields_total"] == 5  # 4 members + 1 held loan row
    assert audit["request_id"].startswith("EXP-")
