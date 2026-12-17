import pytest

from homehealth.s3_patterns import (
    LoadManifest,
    check_contract,
    recommend_clustering,
    recommend_warehouse,
    s3_partition_key,
)


def test_partition_key_hive_style():
    assert s3_partition_key("visits", "2026-12-17", "part-0.parquet") == (
        "visits/dt=2026-12-17/part-0.parquet"
    )


@pytest.mark.parametrize("dt", ["20261217", "2026/12/17", ""])
def test_partition_key_rejects_bad_date(dt):
    with pytest.raises(ValueError):
        s3_partition_key("visits", dt, "a.parquet")


def test_manifest_idempotent_retry_and_backfill():
    m = LoadManifest()
    files = {"visits/dt=2026-12-17/a.parquet": b"rows"}
    plan = m.plan(files)
    assert plan == {"load": list(files), "skip": [], "conflict": []}
    m.record(files, plan["load"])
    # Retry / backfill of the same file: skipped, never double-loaded.
    assert m.plan(files)["skip"] == list(files)


def test_manifest_conflict_same_key_new_content():
    m = LoadManifest()
    key = "visits/dt=2026-12-17/a.parquet"
    m.record({key: b"v1"}, [key])
    plan = m.plan({key: b"v2-changed"})
    assert plan["conflict"] == [key] and plan["load"] == []


def test_contract_pass_and_violations():
    contract = {"visit_id": str, "duration_min": int}
    assert check_contract([{"visit_id": "v1", "duration_min": 30}], contract) == []
    problems = check_contract(
        [{"visit_id": None, "duration_min": "30"}, {"duration_min": True}], contract
    )
    assert any("visit_id is null" in p for p in problems)
    assert any("expected int" in p for p in problems)
    assert any("missing column visit_id" in p for p in problems)


def test_clustering_only_when_queries_filter_on_date():
    cols = [
        {"name": "visit_date", "is_date": True, "filter_share": 0.8},
        {"name": "clinician_id", "is_date": False, "filter_share": 0.9},
    ]
    assert recommend_clustering(cols) == "visit_date"
    cols[0]["filter_share"] = 0.2
    assert recommend_clustering(cols) is None


def test_warehouse_sizing_cost_conservative():
    assert recommend_warehouse(100_000, 2)["size"] == "X-SMALL"
    assert recommend_warehouse(10_000_000, 6)["size"] == "SMALL"
    big = recommend_warehouse(10_000_000, 20)
    assert big["workload_isolation"] is True
    assert big["auto_suspend_seconds"] == 60
    with pytest.raises(ValueError):
        recommend_warehouse(-1, 1)
