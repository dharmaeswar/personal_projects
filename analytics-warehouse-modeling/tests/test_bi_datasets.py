"""Tests for BI dataset preparation (src/bi_datasets.py)."""
import pytest

from src.bi_datasets import dataset_sql, prepare_bi_datasets
from src.loader import load_reference_data, load_usage_events
from src.marts import build_marts
from src.model import init_warehouse
from src.quality import run_all_checks

ACCOUNTS = [{"account_id": "ACCT-1", "account_name": "A", "account_type": "production",
             "owner_team": "t1", "created_date": "2024-01-01"}]
REGIONS = [{"region_code": "us-east-1", "region_name": "US East", "country": "United States"}]


def _event(eid, date="2026-11-12"):
    return {"event_id": eid, "account_id": "ACCT-1", "service_code": "COMPUTE",
            "service_name": "Compute Service", "tier": "standard",
            "pricing_model": "on-demand", "region_code": "us-east-1",
            "usage_date": date, "usage_qty": 10.0, "cost_usd": 4.2,
            "unit": "vCPU-hours"}


@pytest.fixture
def loaded(tmp_path):
    c = init_warehouse(str(tmp_path / "test.db"))
    load_reference_data(c, ACCOUNTS, REGIONS)
    load_usage_events(c, [_event("E1"), _event("E2", date="2026-11-11")], "b1")
    checks = run_all_checks(c, run_date="2026-11-13")
    build_marts(c, checks, "2026-11-13")
    yield c
    c.close()


def test_prepare_returns_three_validated_datasets(loaded):
    datasets = prepare_bi_datasets(loaded, "2026-11-13")
    assert [d["name"] for d in datasets] == [
        "service_adoption_monthly", "cost_by_tier", "data_quality_by_run"]
    adoption = datasets[0]
    assert adoption["source_mart"] == "mart_service_adoption"
    assert adoption["row_count"] == 1
    assert adoption["newest_usage_date"] == "2026-11-12"
    assert adoption["freshness_lag_days"] == 1
    assert adoption["fresh"] is True
    assert adoption["sql"].startswith("SELECT year, month, service_code")
    assert set(adoption["bi_tools"]) == {"Tableau", "Hex", "Looker"}


def test_stale_dataset_is_flagged_not_hidden(loaded):
    datasets = prepare_bi_datasets(loaded, "2026-11-20")
    assert all(d["fresh"] is False for d in datasets)
    assert datasets[0]["freshness_lag_days"] == 8


def test_missing_mart_raises(tmp_path):
    c = init_warehouse(str(tmp_path / "empty.db"))
    c.execute(
        "INSERT INTO dim_date (date_key, date_value, year, month, day,"
        " quarter, weekday, is_weekend) VALUES (20261112, '2026-11-12',"
        " 2026, 11, 12, 4, 2, 0)")
    c.commit()
    with pytest.raises(ValueError, match="does not exist"):
        prepare_bi_datasets(c, "2026-11-13")
    c.close()


def test_no_usage_dates_raises(tmp_path):
    c = init_warehouse(str(tmp_path / "empty2.db"))
    with pytest.raises(ValueError, match="no usage dates loaded"):
        prepare_bi_datasets(c, "2026-11-13")
    c.close()


def test_duplicate_grain_key_raises(loaded):
    # Build a mart-like table without a primary key and duplicate a grain.
    loaded.execute(
        "CREATE TABLE dup_mart (tier TEXT, account_type TEXT, total_usage REAL)")
    loaded.execute(
        "INSERT INTO dup_mart VALUES ('standard', 'production', 1.0)")
    loaded.execute(
        "INSERT INTO dup_mart VALUES ('standard', 'production', 2.0)")
    from src.bi_datasets import _check_grain_unique
    with pytest.raises(ValueError, match="duplicate rows"):
        _check_grain_unique(loaded, "dup_mart", ["tier", "account_type"])


def test_dataset_sql_lists_grain_then_measures():
    spec = {"source_mart": "mart_cost_by_tier",
            "grain": ["tier", "account_type"],
            "measures": ["total_cost_usd"]}
    assert dataset_sql(spec) == (
        "SELECT tier, account_type, total_cost_usd "
        "FROM mart_cost_by_tier ORDER BY tier, account_type")
