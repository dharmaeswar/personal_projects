"""Tests for the Snowflake gold-mart export."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from title_lakehouse import snowflake_export as sf


def test_export_writes_one_csv_per_tabular_mart(run, tmp_path):
    out = tmp_path / "snowflake"
    summary = sf.export_gold_to_snowflake(run["out"] / "gold", out)
    assert sorted(summary["marts"]) == [
        "daily_closing_volume", "escrow_aging", "title_defect_rate",
    ]
    for mart, entry in summary["marts"].items():
        assert entry["reconciliation_diff"] == 0
        assert entry["gold_rows"] == entry["csv_rows"] > 0
        assert Path(entry["csv_file"]).exists()
    assert "rag_features" in summary["manifest"]["skipped"]


def test_export_csv_content_matches_gold(run, tmp_path):
    out = tmp_path / "snowflake"
    sf.export_gold_to_snowflake(run["out"] / "gold", out)
    from title_lakehouse.delta import DeltaTable
    expected = DeltaTable(run["out"] / "gold" / "daily_closing_volume").read()
    got = pd.read_csv(out / "daily_closing_volume.csv")
    assert list(got.columns) == list(expected.columns)
    assert len(got) == len(expected)
    assert float(got["total_loan"].sum()) == pytest.approx(
        float(expected["total_loan"].sum()))


def test_sql_file_has_ddl_and_copy_for_each_mart(run, tmp_path):
    out = tmp_path / "snowflake"
    sf.export_gold_to_snowflake(run["out"] / "gold", out)
    sql = (out / "snowflake_load.sql").read_text(encoding="utf-8")
    for mart in sf.EXPORT_MARTS:
        assert f"CREATE OR REPLACE TABLE title_lakehouse.{mart}" in sql
        assert f"COPY INTO title_lakehouse.{mart}" in sql
        assert f"@title_lakehouse_stage/{mart}.csv" in sql
    assert "NUMBER" in sql and "VARCHAR" in sql


def test_export_is_deterministic(run, tmp_path):
    out1 = tmp_path / "one"
    out2 = tmp_path / "two"
    s1 = sf.export_gold_to_snowflake(run["out"] / "gold", out1)
    s2 = sf.export_gold_to_snowflake(run["out"] / "gold", out2)
    for mart in sf.EXPORT_MARTS:
        a = (out1 / f"{mart}.csv").read_bytes()
        b = (out2 / f"{mart}.csv").read_bytes()
        assert a == b
        e1 = {k: v for k, v in s1["marts"][mart].items() if k != "csv_file"}
        e2 = {k: v for k, v in s2["marts"][mart].items() if k != "csv_file"}
        assert e1 == e2  # csv_file paths differ by out dir, by design


def test_missing_mart_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        sf.export_gold_to_snowflake(tmp_path / "no_gold_here",
                                    tmp_path / "out")
