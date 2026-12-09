"""Tests for the streaming module (Autoloader + DLT expectations + watermark + MERGE)."""
import json
import os

import pandas as pd
import pytest

from claims_platform.data import make_claims
from claims_platform.streaming import (
    DROP_EXPECTATIONS,
    FAIL_EXPECTATION,
    apply_expectations,
    apply_watermark,
    expectation_violation,
    merge_upsert,
    run_streaming,
    split_into_batches,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def claims():
    return make_claims()


def test_batches_cover_all_rows_exactly_once_in_arrival_order(claims):
    batches = split_into_batches(claims, batch_size=25)
    assert len(batches) == 13
    assert sum(len(b) for b in batches) == len(claims) == 324
    all_rows = pd.concat(batches, ignore_index=True)
    assert (all_rows["claim_id"].value_counts().sort_index().equals(
        claims["claim_id"].value_counts().sort_index()))
    assert all_rows["ingested_at"].is_monotonic_increasing


def test_batch_size_respected(claims):
    batches = split_into_batches(claims, batch_size=100)
    assert [len(b) for b in batches] == [100, 100, 100, 24]


@pytest.mark.parametrize("field,value,expectation", [
    ("member_id", None, "valid_member_id"),
    ("paid_amount", -5.0, "non_negative_paid"),
    ("diag_code", "XXX", "known_diag_code"),
    ("service_date", pd.Timestamp("2027-03-01"), "service_date_in_range"),
])
def test_each_drop_expectation_names_its_rule(claims, field, value, expectation):
    row = claims.iloc[0].copy()
    row[field] = value
    if field == "paid_amount":
        row["paid_amount"] = -5.0
    assert expectation_violation(row) == expectation


def test_arithmetic_mismatch_is_dropped(claims):
    row = claims.iloc[0].copy()
    row["paid_amount"] = row["paid_amount"] + 57.25
    assert expectation_violation(row) == "paid_amount_arithmetic"


def test_clean_row_passes_all_expectations(claims):
    row = claims.iloc[0].copy()
    assert expectation_violation(row) is None


def test_expectations_drop_bad_rows_and_name_them(claims):
    passed, dropped, failed, rep = apply_expectations(claims)
    assert failed is False
    assert set(dropped["expectation"].unique()) <= set(DROP_EXPECTATIONS)
    assert len(passed) + len(dropped) == len(claims)
    # 324 raw - 24 quarantined = 300 pass. The 4 late duplicate copies carry
    # paid_amount $1.00 higher than the original, so the arithmetic
    # expectation catches them here (the batch pipeline dedups them first);
    # either way they never reach silver, and silver still holds 300 rows.
    assert len(passed) == 300
    assert rep["dropped_by_expectation"]["valid_member_id"] == 5
    assert rep["dropped_by_expectation"]["non_negative_paid"] == 4
    assert rep["dropped_by_expectation"]["known_diag_code"] == 3
    assert rep["dropped_by_expectation"]["service_date_in_range"] == 3
    assert rep["dropped_by_expectation"]["paid_amount_arithmetic"] == 9


def test_expect_or_fail_fails_the_whole_batch(claims):
    batch = claims.iloc[:10].copy()
    batch.loc[batch.index[3], "claim_id"] = None
    passed, dropped, failed, rep = apply_expectations(batch)
    assert failed is True
    assert len(passed) == 0
    assert rep["failed_expectation"] == FAIL_EXPECTATION


def test_watermark_drops_only_late_rows(claims):
    passed, _, _, _ = apply_expectations(claims)
    on_time, late = apply_watermark(passed, watermark_days=7)
    assert len(on_time) + len(late) == len(passed)
    assert len(late) > 0  # 7-day window is far narrower than the 76-day feed
    on_time_wide, late_wide = apply_watermark(passed, watermark_days=120)
    assert len(late_wide) == 0
    assert len(on_time_wide) == len(passed)


def test_merge_upsert_keeps_latest_copy(claims):
    base = claims.iloc[:5].copy()
    later = base.iloc[:2].copy()
    later["ingested_at"] = later["ingested_at"] + pd.Timedelta(hours=2)
    later["paid_amount"] = later["paid_amount"] + 1.00
    merged = merge_upsert(base, later)
    assert len(merged) == 5
    for cid in later["claim_id"]:
        row = merged[merged["claim_id"] == cid].iloc[0]
        assert row["paid_amount"] == later[later["claim_id"] == cid].iloc[0]["paid_amount"]


def test_end_to_end_streaming_run(claims):
    silver, report = run_streaming(claims)
    assert report["silver_rows"] == 300
    assert report["unique_claim_ids"] == 300
    assert report["reconciliation"] is True
    assert report["failed_batches"] == []
    assert report["late_rows_dropped"] == 0
    assert report["dropped_rows"] == 24
    assert report["total_paid"] > 0
    assert silver["paid_amount"].min() >= 0


def test_workflows_job_is_a_dag_with_unity_catalog_target():
    with open(os.path.join(ROOT, "pipelines", "claims_streaming_job.json")) as fh:
        job = json.load(fh)
    assert job["tags"]["project"] == "databricks-claims-data-platform"
    assert "claims" in job["description"]  # Unity Catalog catalog 'claims'
    keys = [t["task_key"] for t in job["tasks"]]
    assert keys == ["autoloader_ingest", "dlt_pipeline", "gold_aggregates",
                    "ml_scoring", "quality_gate"]
    deps = {t["task_key"]: [d["task_key"] for d in t.get("depends_on", [])]
            for t in job["tasks"]}
    assert deps["dlt_pipeline"] == ["autoloader_ingest"]
    assert deps["quality_gate"] == ["gold_aggregates", "ml_scoring"]
    assert deps["autoloader_ingest"] == []


def test_dlt_definition_matches_streaming_module():
    with open(os.path.join(ROOT, "pipelines", "claims_dlt.json")) as fh:
        dlt = json.load(fh)
    assert dlt["catalog"] == "claims"
    assert dlt["schema"] == "silver"
    by_name = {e["name"]: e["type"] for e in dlt["expectations"]}
    for name in DROP_EXPECTATIONS:
        assert by_name[name] == "expect_or_drop"
    assert by_name[FAIL_EXPECTATION] == "expect_or_fail"
    assert dlt["streaming_tables"][0]["watermark"] == "service_date, 120 days"
