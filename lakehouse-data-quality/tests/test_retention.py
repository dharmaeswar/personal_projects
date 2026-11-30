"""Tests for the retention and archival module (lakehouse.retention)."""

import json

import pandas as pd
import pytest

from lakehouse.checks import MAX_ORDER_DATE
from lakehouse.data import generate_bronze
from lakehouse.pipeline import build_gold, build_silver
from lakehouse.retention import (
    RETENTION_POLICIES,
    apply_retention,
    evaluate_retention,
    policy_for,
)

AS_OF = MAX_ORDER_DATE  # 2026-11-30


@pytest.fixture(scope="module")
def built():
    bronze = generate_bronze()
    silver, quarantine = build_silver(
        bronze["orders"], bronze["customers"], bronze["products"]
    )
    gold = build_gold(silver, bronze["products"])
    return bronze, silver, quarantine, gold


def _frame(dates, key_prefix="O"):
    return pd.DataFrame(
        {
            "order_id": [f"{key_prefix}{i:05d}" for i in range(len(dates))],
            "order_date": pd.to_datetime(dates),
            "amount": [10.0] * len(dates),
        }
    )


def test_policies_are_written_for_every_layer():
    assert policy_for("bronze/orders") == 90
    assert policy_for("silver/orders") == 365
    assert policy_for("silver/quarantine") == 30
    assert policy_for("gold/daily_revenue") == 2555
    assert set(RETENTION_POLICIES) == {
        "bronze/orders",
        "silver/orders",
        "silver/quarantine",
        "gold/daily_revenue",
    }


def test_unknown_table_has_no_policy():
    with pytest.raises(KeyError):
        policy_for("bronze/customers")


def test_partition_inside_window_is_kept():
    df = _frame(["2026-11-15", "2026-11-20"])
    out = evaluate_retention(df, "order_date", 90, AS_OF)
    assert set(out["action"]) == {"keep"}
    assert "inside the retention window" in out["reason"].iloc[0]


def test_partition_older_than_policy_is_archived():
    df = _frame(["2026-06-01", "2026-11-20"])
    out = evaluate_retention(df, "order_date", 90, AS_OF)
    by_date = out.set_index("partition_date")["action"].to_dict()
    assert by_date["2026-06-01"] == "archive"
    assert by_date["2026-11-20"] == "keep"
    assert "90-day" in out[out["partition_date"] == "2026-06-01"]["reason"].iloc[0]


def test_partition_exactly_at_cutoff_is_kept():
    # Cutoff is as_of - 90 days = 2026-09-01; a partition ON the cutoff is
    # not older than the window, so it stays live.
    df = _frame(["2026-09-01", "2026-08-31"])
    out = evaluate_retention(df, "order_date", 90, AS_OF)
    by_date = out.set_index("partition_date")["action"].to_dict()
    assert by_date["2026-09-01"] == "keep"
    assert by_date["2026-08-31"] == "archive"


def test_legal_hold_keeps_an_expired_partition():
    df = _frame(["2026-06-01", "2026-06-02"])
    out = evaluate_retention(
        df, "order_date", 90, AS_OF,
        legal_hold_keys={"O00000"}, key_col="order_id",
    )
    by_date = out.set_index("partition_date")["action"].to_dict()
    assert by_date["2026-06-01"] == "keep"  # holds O00000
    assert by_date["2026-06-02"] == "archive"
    assert "legal hold" in out[out["partition_date"] == "2026-06-01"]["reason"].iloc[0]


def test_apply_writes_archive_files_and_audit_log(tmp_path):
    df = _frame(["2026-06-01", "2026-06-01", "2026-11-20"])
    kept, archived, summary = apply_retention(
        df, "order_date", 90, AS_OF, tmp_path / "archive", "bronze/orders"
    )
    assert len(kept) == 1 and len(archived) == 2
    assert (tmp_path / "archive" / "2026-06-01.parquet").exists()
    assert not (tmp_path / "archive" / "2026-11-20.parquet").exists()
    audit = json.loads((tmp_path / "archive" / "_retention_audit.json").read_text())
    assert len(audit) == 1
    assert audit[0]["table"] == "bronze/orders"
    assert audit[0]["partition_date"] == "2026-06-01"
    assert audit[0]["rows"] == 2
    assert summary["partitions_archived"] == 1
    assert summary["rows_archived"] == 2
    assert summary["rows_kept"] == 1


def test_apply_is_idempotent_on_the_kept_frame(tmp_path):
    df = _frame(["2026-06-01", "2026-11-20"])
    kept, _, _ = apply_retention(
        df, "order_date", 90, AS_OF, tmp_path / "archive", "bronze/orders"
    )
    kept2, archived2, summary2 = apply_retention(
        kept, "order_date", 90, AS_OF, tmp_path / "archive", "bronze/orders"
    )
    assert len(archived2) == 0
    assert summary2["partitions_archived"] == 0
    assert len(kept2) == len(kept)


def test_empty_frame_decides_nothing(tmp_path):
    df = _frame([])
    out = evaluate_retention(df, "order_date", 90, AS_OF)
    assert out.empty
    kept, archived, summary = apply_retention(
        df, "order_date", 90, AS_OF, tmp_path / "archive", "bronze/orders"
    )
    assert kept.empty and archived.empty
    assert summary["partitions"] == 0


def test_non_positive_policy_is_rejected():
    df = _frame(["2026-11-20"])
    with pytest.raises(ValueError):
        evaluate_retention(df, "order_date", 0, AS_OF)


def test_real_bronze_archives_old_partitions_and_keeps_gold(built, tmp_path):
    bronze, silver, quarantine, gold = built
    kept, archived, summary = apply_retention(
        bronze["orders"], "order_date", policy_for("bronze/orders"),
        AS_OF, tmp_path / "bronze", "bronze/orders",
    )
    # Bronze spans Jan–Nov 2026; the 90-day window keeps only Sep 1 onward.
    assert summary["partitions_archived"] > 0
    assert summary["rows_archived"] > 0
    assert kept["order_date"].min() >= pd.Timestamp("2026-09-01")
    _, _, gold_summary = apply_retention(
        gold, "order_date", policy_for("gold/daily_revenue"),
        AS_OF, tmp_path / "gold", "gold/daily_revenue",
    )
    assert gold_summary["partitions_archived"] == 0
    assert gold_summary["rows_kept"] == len(gold)
