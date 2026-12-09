"""Snowflake delivery of the gold marts (Databricks SQL -> Snowflake).

The lakehouse builds its gold marts on Databricks; this module publishes
the tabular marts to Snowflake so downstream teams can query them there.
It reads each gold Delta table, writes one Snowflake-ready CSV per mart,
and emits a ``snowflake_load.sql`` file with the CREATE TABLE + COPY INTO
statements for a named stage (``@title_lakehouse_stage``).

The ``rag_features`` mart is intentionally skipped: its list-valued
``features`` column has no clean CSV form, and Snowflake consumers do not
need it. Nothing here connects to Snowflake or Databricks — the files are
the loadable artefacts, and the SQL is what a real load job would run.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .delta import DeltaTable

# Tabular gold marts only; rag_features has a list column and is skipped.
EXPORT_MARTS = ("daily_closing_volume", "title_defect_rate", "escrow_aging")

_STAGE = "@title_lakehouse_stage"


def _snowflake_type(dtype) -> str:
    if pd.api.types.is_integer_dtype(dtype):
        return "NUMBER"
    if pd.api.types.is_float_dtype(dtype):
        return "FLOAT"
    if pd.api.types.is_bool_dtype(dtype):
        return "BOOLEAN"
    if pd.api.types.is_datetime64_any_dtype(dtype):
        return "TIMESTAMP_NTZ"
    return "VARCHAR"


def _ddl(table: str, df: pd.DataFrame) -> str:
    cols = ",\n    ".join(
        f'"{c}" {_snowflake_type(df[c].dtype)}' for c in df.columns
    )
    return (
        f"CREATE OR REPLACE TABLE title_lakehouse.{table} (\n    {cols}\n);\n\n"
        f"COPY INTO title_lakehouse.{table}\n"
        f"FROM {_STAGE}/{table}.csv\n"
        f"FILE_FORMAT = (TYPE = 'CSV' HEADER = TRUE FIELD_OPTIONALLY_ENCLOSED_BY = '\"');\n"
    )


def export_gold_to_snowflake(gold_dir: Path | str,
                             out_dir: Path | str) -> dict:
    """Export tabular gold marts to Snowflake-ready CSVs + load SQL.

    Returns a summary with one entry per mart: source row count, exported
    row count, CSV path, and the reconciliation difference (must be 0).
    Raises FileNotFoundError when a gold mart is missing.
    """
    gold_dir = Path(gold_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary: dict = {"marts": {}, "sql_file": str(out_dir / "snowflake_load.sql")}
    sql_parts = [
        "-- Snowflake load for Title & Escrow gold marts.",
        "-- Stage the CSVs at @title_lakehouse_stage, then run this file.",
        "-- Generated locally from the Databricks gold Delta tables.",
        "",
    ]
    for mart in EXPORT_MARTS:
        table = DeltaTable(gold_dir / mart)
        df = table.read()
        if df is None:
            raise FileNotFoundError(f"gold mart not built: {mart}")
        csv_path = out_dir / f"{mart}.csv"
        df.to_csv(csv_path, index=False)
        # Reconciliation: what Snowflake would load must equal gold.
        reloaded = pd.read_csv(csv_path)
        diff = int(len(df) - len(reloaded))
        summary["marts"][mart] = {
            "gold_rows": int(len(df)),
            "csv_rows": int(len(reloaded)),
            "reconciliation_diff": diff,
            "csv_file": str(csv_path),
        }
        sql_parts.append(_ddl(mart, df))
    (out_dir / "snowflake_load.sql").write_text("\n".join(sql_parts),
                                                encoding="utf-8")
    summary["manifest"] = {
        "marts": sorted(summary["marts"]),
        "skipped": ["rag_features"],
        "skip_reason": "list-valued features column has no clean CSV form",
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8")
    return summary
