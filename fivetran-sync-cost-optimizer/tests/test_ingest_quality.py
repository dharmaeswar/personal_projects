from datetime import datetime

import pytest

from sync_cost.ingest import (
    CustomIngestion, FakeSourceApi, SourceRecord, validate_record,
)
from sync_cost.quality import (
    AccessPolicy, check_completeness, check_freshness, check_schema,
    check_uniqueness, classify_columns, mask_value, run_quality_checks,
)

NOW = datetime(2026, 12, 4, 12, 0, 0)


# ------------------------------------------------------------- ingestion


def source():
    return FakeSourceApi([
        SourceRecord("a", "2026-12-03T09:00:00", {"name": "Acme"}),
        SourceRecord("b", "2026-12-03T10:00:00", {"name": "Bright"}),
        SourceRecord("", "2026-12-03T11:00:00", {"name": "Bad Row"}),
        SourceRecord("a", "2026-12-03T12:00:00", {"name": "Acme again"}),
    ])


def test_fetch_since_returns_only_newer_records():
    api = source()
    assert [r.record_id for r in api.fetch_since("2026-12-03T09:30:00")] == \
        ["b", "", "a"]
    assert api.fetch_since("2026-12-03T12:00:00") == []


def test_fetch_since_respects_limit():
    assert len(source().fetch_since(None, limit=2)) == 2


def test_ingest_loads_dedupes_and_quarantines():
    result = CustomIngestion(source()).run(watermark=None)
    assert result.loaded == 2
    assert result.duplicates_skipped == 1
    assert result.quarantined == 1
    assert result.new_watermark == "2026-12-03T10:00:00"
    assert len(result.quarantine_reasons) == 1


def test_second_run_with_watermark_loads_only_new_records():
    ingestion = CustomIngestion(source())
    first = ingestion.run(watermark=None)
    second = ingestion.run(watermark=first.new_watermark)
    # The 12:00 duplicate of "a" is skipped; the bad row is quarantined.
    assert second.loaded == 0
    assert second.duplicates_skipped == 1
    assert second.quarantined == 1


def test_validate_record_flags_empty_id_and_timestamp():
    assert validate_record(SourceRecord("", "", {}))
    assert validate_record(SourceRecord("x", "2026-12-03T09:00:00", {})) == []


# -------------------------------------------------------------- quality


def rows():
    return [
        {"id": 1, "email": "a@example.com",
         "updated_at": "2026-12-04T11:00:00"},
        {"id": 2, "email": None, "updated_at": "2026-12-04T11:30:00"},
        {"id": 3, "email": "c@example.com",
         "updated_at": "2026-12-04T10:00:00"},
    ]


def test_completeness_fails_above_threshold():
    # 1 null in 3 rows = 33% null, above the 5% allowance.
    result = check_completeness(rows(), "email", 0.05)
    assert result.passed is False
    assert "33.3% null" in result.measured


def test_completeness_passes_when_nulls_are_within_allowance():
    assert check_completeness(rows(), "email", 0.5).passed is True


def test_completeness_fails_on_empty_table():
    assert check_completeness([], "email").passed is False


def test_uniqueness_fails_on_duplicate_keys():
    dupes = rows() + [{"id": 1, "email": "d@example.com",
                       "updated_at": "2026-12-04T11:45:00"}]
    assert check_uniqueness(dupes, "id").passed is False
    assert check_uniqueness(rows(), "id").passed is True


def test_freshness_passes_when_newest_row_is_young():
    result = check_freshness(rows(), "updated_at", NOW, 1440)
    assert result.passed is True
    assert "30 minutes old" in result.measured


def test_freshness_fails_when_newest_row_is_old():
    assert check_freshness(rows(), "updated_at", NOW, 10).passed is False


def test_freshness_fails_with_no_timestamps():
    assert check_freshness([{"id": 1}], "updated_at", NOW).passed is False


def test_schema_fails_when_a_column_is_missing():
    result = check_schema(rows(), ["id", "email", "missing_col"])
    assert result.passed is False
    assert "missing_col" in result.detail
    assert check_schema(rows(), ["id", "email"]).passed is True


def test_run_quality_checks_aggregates_all_rules():
    results = run_quality_checks(rows(), {
        "completeness": {"email": 0.05},
        "uniqueness": ["id"],
        "freshness": {"column": "updated_at", "max_age_minutes": 1440},
        "schema": ["id", "email", "updated_at"],
    }, NOW)
    assert len(results) == 4
    assert sum(1 for r in results if r.passed) == 3


# ------------------------------------------------------------ governance


def test_classify_columns_names_pii_kinds():
    out = classify_columns([
        "id", "customer_email", "phone_number", "ssn", "full_name",
        "street_address", "date_of_birth", "account_number", "amount",
    ])
    assert out == {
        "id": "not_pii",
        "customer_email": "email",
        "phone_number": "phone",
        "ssn": "ssn",
        "full_name": "person_name",
        "street_address": "street_address",
        "date_of_birth": "date_of_birth",
        "account_number": "account_number",
        "amount": "not_pii",
    }


def test_mask_value_methods():
    assert mask_value("a@example.com", "redact") == "***"
    assert mask_value("a@example.com", "partial") == "***.com"
    hashed = mask_value("a@example.com", "hash")
    assert len(hashed) == 16
    assert hashed == mask_value("a@example.com", "hash")
    assert mask_value(None, "redact") is None
    with pytest.raises(ValueError, match="unknown masking method"):
        mask_value("x", "scramble")


def test_access_policy_wildcard_and_specific_columns():
    policy = AccessPolicy({
        "analyst": {"accounts": ["id", "name"]},
        "data-engineer": {"accounts": ["*"]},
    })
    assert policy.can_read("analyst", "accounts", "id") is True
    assert policy.can_read("analyst", "accounts", "email") is False
    assert policy.can_read("data-engineer", "accounts", "email") is True
    assert policy.can_read("analyst", "other_table", "id") is False
    assert policy.can_read("auditor", "accounts", "id") is False
