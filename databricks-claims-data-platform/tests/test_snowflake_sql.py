"""Structural tests for snowflake/gold_views.sql.

The SQL is production-shaped Snowflake for the same gold tables the local
pipeline publishes; it is NOT executed against Snowflake. These tests check
the file is well-formed and that every object and column it names matches
the pipeline's real outputs (claims_platform/transforms.py, ml.py).
"""

from pathlib import Path

SQL_PATH = Path(__file__).resolve().parents[1] / "snowflake" / "gold_views.sql"


def _sql():
    return SQL_PATH.read_text(encoding="utf-8")


def test_sql_file_exists_and_is_not_empty():
    assert SQL_PATH.exists()
    assert len(_sql().strip()) > 500


def test_balanced_parentheses_and_no_tabs():
    sql = _sql()
    assert sql.count("(") == sql.count(")")
    assert "\t" not in sql


def test_database_and_schemas():
    sql = _sql()
    assert "CREATE DATABASE IF NOT EXISTS CLAIMS;" in sql
    for schema in ("CLAIMS.BRONZE", "CLAIMS.SILVER", "CLAIMS.GOLD"):
        assert f"CREATE SCHEMA IF NOT EXISTS {schema};" in sql


def test_silver_tables_match_pipeline_columns():
    sql = _sql()
    for table in ("CLAIMS.SILVER.CLAIMS_CLEANSED", "CLAIMS.SILVER.CLAIMS_QUARANTINE"):
        assert f"CREATE TABLE IF NOT EXISTS {table} (" in sql
    for col in ("claim_id", "member_id", "service_date", "plan", "diag_group",
                "billed_amount", "adjustment", "paid_amount", "ingested_at"):
        assert col in sql


def test_gold_daily_columns_match_aggregate_daily():
    sql = _sql()
    assert "CREATE TABLE IF NOT EXISTS CLAIMS.GOLD.DAILY_PAID (" in sql
    daily = sql.split("CREATE TABLE IF NOT EXISTS CLAIMS.GOLD.DAILY_PAID (")[1]
    daily = daily.split(");")[0]
    for col in ("service_date", "plan", "total_paid", "claim_count", "avg_paid"):
        assert col in daily
    assert "PRIMARY KEY (service_date, plan)" in daily


def test_gold_monthly_columns_match_aggregate_monthly():
    sql = _sql()
    assert "CREATE TABLE IF NOT EXISTS CLAIMS.GOLD.MONTHLY_PAID (" in sql
    monthly = sql.split("CREATE TABLE IF NOT EXISTS CLAIMS.GOLD.MONTHLY_PAID (")[1]
    monthly = monthly.split(");")[0]
    for col in ("service_month", "plan", "diag_group", "total_paid", "claim_count"):
        assert col in monthly
    assert "PRIMARY KEY (service_month, plan, diag_group)" in monthly


def test_model_scores_columns_match_score_claims():
    sql = _sql()
    assert "CREATE TABLE IF NOT EXISTS CLAIMS.GOLD.MODEL_SCORES (" in sql
    scores = sql.split("CREATE TABLE IF NOT EXISTS CLAIMS.GOLD.MODEL_SCORES (")[1]
    scores = scores.split(");")[0]
    for col in ("claim_id", "predicted_paid", "residual", "residual_z", "model_flag"):
        assert col in scores


def test_gold_refresh_rebuilds_from_silver():
    sql = _sql()
    assert "INSERT OVERWRITE INTO CLAIMS.GOLD.DAILY_PAID" in sql
    assert "INSERT OVERWRITE INTO CLAIMS.GOLD.MONTHLY_PAID" in sql
    assert "FROM CLAIMS.SILVER.CLAIMS_CLEANSED" in sql
    assert "GROUP BY service_date, plan" in sql
    assert "GROUP BY service_month, plan, diag_group" in sql


def test_reporting_views_exist():
    sql = _sql()
    for view in ("CLAIMS.GOLD.VW_DAILY_PAID_BY_PLAN",
                 "CLAIMS.GOLD.VW_QUARANTINE_BY_REASON",
                 "CLAIMS.GOLD.VW_REVIEW_QUEUE"):
        assert f"CREATE OR REPLACE VIEW {view} AS" in sql
    assert "WHERE model_flag = 'high_residual'" in sql


def test_no_cloud_run_claimed():
    sql = _sql()
    assert "NOT been" in sql and "executed against a Snowflake account" in sql
    assert "no cloud run is claimed" in sql
