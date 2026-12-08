"""Tests for data-quality checks, PII handling, monitoring, and Snowflake DDL."""

from datetime import datetime, timedelta, timezone

from selfservice import quality
from selfservice.mapping import STANDARD_MODEL, generate_validation_pattern
from selfservice.models import ValidationRule
from selfservice.monitoring import IncidentStore
from selfservice.snowflake import target_table_ddl, validate_ddl


def _rules() -> list[ValidationRule]:
    return [
        ValidationRule(target_field="client_id", required=True),
        ValidationRule(target_field="email",
                       pattern=generate_validation_pattern(
                           next(t for t in STANDARD_MODEL if t.name == "email")),
                       required=True),
        ValidationRule(target_field="postal_code",
                       pattern=generate_validation_pattern(
                           next(t for t in STANDARD_MODEL if t.name == "postal_code"))),
        ValidationRule(target_field="state", allowed_values=["NY", "TX", "CA"]),
    ]


def test_quality_report_quarantines_bad_rows_only():
    rows = [
        {"client_id": "C001", "email": "ada@example.com", "postal_code": "14201", "state": "NY"},
        {"client_id": "C002", "email": "not-an-email", "postal_code": "14201", "state": "NY"},
        {"client_id": "", "email": "grace@example.com", "postal_code": "ABC", "state": "ZZ"},
    ]
    report = quality.run_quality_checks("ds1", rows, _rules())
    assert report.rows_checked == 3
    assert report.rows_passed == 1
    assert report.rows_quarantined == 2
    assert {i.row for i in report.issues} == {1, 2}


def test_mask_pii_keeps_last_four():
    assert quality.mask_pii("ada@example.com") == "***********.com"
    assert quality.mask_pii("123") == "***"


def test_detect_pii_fields():
    found = quality.detect_pii_fields(["cust_id", "email_address", "premium", "dob"])
    assert set(found) == {"email_address", "dob"}


def test_incident_escalation_after_window():
    store = IncidentStore()
    inc = store.open("load failed", "critical", "ds1")
    # Critical window is 15 minutes; jump 20 minutes ahead.
    future = datetime.now(timezone.utc) + timedelta(minutes=20)
    escalated = store.escalate_overdue(now=future)
    assert [i.incident_id for i in escalated] == [inc.incident_id]
    assert inc.status == "escalated"


def test_incident_acknowledge_and_resolve():
    store = IncidentStore()
    inc = store.open("stale extract", "low", "ds1")
    assert store.acknowledge(inc.incident_id).status == "acknowledged"
    assert store.resolve(inc.incident_id).status == "resolved"
    assert store.list_open() == []


def test_snowflake_ddl_is_structurally_valid():
    ddl = target_table_ddl()
    assert validate_ddl(ddl) == []
    assert "CLIENT_ID VARCHAR NOT NULL" in ddl
    assert "PREMIUM_AMOUNT NUMBER(38,6)" in ddl
    assert "DATE_OF_BIRTH DATE" in ddl
