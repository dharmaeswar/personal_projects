"""Tests for the insurance data ingestion pipeline."""

import pandas as pd
import pytest

from ingestion.batch import PRODUCTS, dedupe_latest, seed_claims, seed_policies
from ingestion.streaming import EventQueue, run_consumer
from orchestration.catalog import Catalog, CatalogEntry
from orchestration.job import build_manifest, run_step
from quality.checks import (
    check_freshness,
    check_not_null,
    check_range,
    check_unique,
    run_all_gates,
)
from transforms.cleanse import cleanse_claims, cleanse_policies, join_policy_claims


def _clean():
    policies, pq = cleanse_policies(
        dedupe_latest(seed_policies(), "policy_id"), PRODUCTS
    )
    claims, cq = cleanse_claims(
        dedupe_latest(seed_claims(), "claim_id"), set(policies["policy_id"])
    )
    return policies, claims, pq, cq


def test_seed_counts():
    assert len(seed_policies()) == 121  # 120 + 1 duplicate delivery
    assert len(seed_claims()) == 201  # 200 + 1 duplicate delivery


def test_dedupe_latest_keeps_newest():
    df = dedupe_latest(seed_policies(), "policy_id")
    assert len(df) == 120
    row = df[df["policy_id"] == "POL-10010"].iloc[0]
    assert row["annual_premium"] != 999.0  # newer delivery wins


def test_cleanse_policies_quarantines_bad_rows():
    policies, _, pq, _ = _clean()
    assert len(policies) == 118  # 120 - negative premium - unknown product
    assert set(pq["quarantine_reason"]) == {
        "non_positive_premium",
        "unknown_product_code",
    }
    assert (policies["annual_premium"] > 0).all()
    assert policies["product_code"].isin(PRODUCTS["product_code"]).all()


def test_cleanse_policies_derived_columns():
    policies, _, _, _ = _clean()
    assert "policy_age_years" in policies.columns
    assert "premium_band" in policies.columns
    assert set(policies["premium_band"].unique()) <= {"LOW", "MEDIUM", "HIGH"}
    assert "product_name" in policies.columns  # dimension join landed


def test_cleanse_claims_quarantines_orphan():
    _, claims, _, cq = _clean()
    assert len(claims) == 199  # 200 - 1 orphan
    assert len(cq) == 1
    assert cq.iloc[0]["quarantine_reason"] == "orphan_claim_no_policy"
    assert cq.iloc[0]["policy_id"] == "POL-99999"


def test_join_policy_claims_totals():
    policies, claims, _, _ = _clean()
    joined = join_policy_claims(policies, claims)
    assert len(joined) == len(policies)
    assert joined["claim_count"].sum() == len(claims)
    assert abs(joined["total_claim_amount"].sum() - claims["claim_amount"].sum()) < 0.01


def test_streaming_offsets_and_dlq():
    queue = EventQueue()
    queue.produce("NEW_BUSINESS", "POL-10001", {"effective_date": "2026-11-29"})
    queue.produce("BAD_TYPE", "POL-10002", {})
    queue.produce("LAPSE", "POL-10003", {"effective_date": "2026-11-29"})
    applied, committed = run_consumer(queue)
    assert len(applied) == 2
    assert len(queue.dlq) == 1
    assert committed == 3
    assert [a["offset"] for a in applied] == [0, 2]


def test_streaming_resume_from_offset():
    queue = EventQueue()
    for i in range(5):
        queue.produce("ENDORSEMENT", f"POL-1000{i}", {})
    applied, committed = run_consumer(queue, from_offset=3)
    assert len(applied) == 2
    assert committed == 5


def test_quality_gates_pass_on_clean_data():
    policies, claims, _, _ = _clean()
    results = run_all_gates(policies, claims, {"mart": policies.head(5)})
    assert all(passed for _, passed, _ in results), results


def test_quality_gates_catch_duplicates():
    policies, _, _, _ = _clean()
    duped = pd.concat([policies, policies.iloc[[0]]], ignore_index=True)
    passed, bad = check_unique(duped, "policy_id")
    assert not passed
    assert len(bad) == 2


def test_quality_gates_catch_null_keys():
    policies, _, _, _ = _clean()
    nulled = policies.copy()
    nulled.loc[0, "policy_id"] = None
    passed, bad = check_not_null(nulled, ["policy_id"])
    assert not passed
    assert len(bad) == 1


def test_quality_range_gate():
    df = pd.DataFrame({"amount": [10.0, -5.0, 200.0]})
    passed, bad = check_range(df, "amount", 0.01, 100)
    assert not passed
    assert len(bad) == 2


def test_freshness_gate():
    fresh = pd.DataFrame({"ingested_at": [pd.Timestamp("2026-11-29")]})
    assert check_freshness(fresh, "ingested_at", 7)[0]
    stale = pd.DataFrame({"ingested_at": [pd.Timestamp("2026-10-01")]})
    assert not check_freshness(stale, "ingested_at", 7)[0]


def test_job_step_retries_then_succeeds():
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("transient")
        return "done"

    ok, attempts, result = run_step("flaky", flaky)
    assert ok and attempts == 3 and result == "done"


def test_job_step_gives_up():
    ok, attempts, error = run_step("broken", lambda: 1 / 0, max_retries=1)
    assert not ok and attempts == 2
    assert "division by zero" in error


def test_manifest_shape():
    manifest = build_manifest(
        "run-1", {"ingest": (True, 1, None), "model": (False, 3, "boom")}
    )
    assert '"run_id": "run-1"' in manifest
    assert '"ok": false' in manifest


def test_catalog_registers_with_lineage():
    catalog = Catalog()
    catalog.register(
        CatalogEntry(
            name="mart_policy_summary",
            owner="data-engineering",
            pii="HIGH",
            lineage="bronze -> stg -> int -> mart_policy_summary",
            row_count=118,
        )
    )
    entry = catalog.to_dict()["mart_policy_summary"]
    assert entry["pii"] == "HIGH"
    assert entry["row_count"] == 118
    assert "int -> mart_policy_summary" in entry["lineage"]


def test_dbt_model_files_exist_and_reference():
    import pathlib

    models = pathlib.Path(__file__).resolve().parent.parent / "models"
    names = {p.name for p in models.glob("*.sql")}
    assert names == {
        "stg_policies.sql",
        "stg_claims.sql",
        "int_policy_claims.sql",
        "mart_policy_summary.sql",
        "mart_claims_by_product.sql",
    }
    assert "ref('stg_policies')" in (models / "int_policy_claims.sql").read_text()
    assert "ref('int_policy_claims')" in (models / "mart_policy_summary.sql").read_text()
