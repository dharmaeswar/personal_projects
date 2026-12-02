"""Tests for data-layer health checks: per-kind thresholds for
PostgreSQL, Redis, ClickHouse and Druid, and the layer roll-up."""

from __future__ import annotations

import pytest

from deployment_guardrails.data_layer import (
    DataStore,
    evaluate_store,
    layer_summary,
    store_status,
)


def pg(**overrides) -> DataStore:
    metrics = {
        "connection_saturation_pct": 45,
        "replication_lag_s": 2,
        "backup_age_hours": 6,
    }
    metrics.update(overrides)
    return DataStore(name="pg-primary", kind="postgresql", metrics=metrics)


def redis(**overrides) -> DataStore:
    metrics = {"hit_rate": 0.97, "evictions_per_min": 0, "memory_pct": 55}
    metrics.update(overrides)
    return DataStore(name="redis-cache", kind="redis", metrics=metrics)


def clickhouse(**overrides) -> DataStore:
    metrics = {"query_p99_ms": 220, "pending_merges": 4}
    metrics.update(overrides)
    return DataStore(name="clickhouse-analytics", kind="clickhouse", metrics=metrics)


def druid(**overrides) -> DataStore:
    metrics = {"ingestion_lag_s": 45, "unloaded_segments": 0}
    metrics.update(overrides)
    return DataStore(name="druid-events", kind="druid", metrics=metrics)


def statuses(store: DataStore) -> dict[str, str]:
    return {f.check: f.status for f in evaluate_store(store)}


def test_healthy_postgres_passes_all_checks() -> None:
    assert statuses(pg()) == {
        "connection_saturation": "pass",
        "replication_lag": "pass",
        "backup_age": "pass",
    }


def test_postgres_connection_saturation_fails_above_85() -> None:
    assert statuses(pg(connection_saturation_pct=92))["connection_saturation"] == "fail"


def test_postgres_replication_lag_warns_above_5s() -> None:
    assert statuses(pg(replication_lag_s=12))["replication_lag"] == "warn"


def test_postgres_stale_backup_fails_above_24h() -> None:
    assert statuses(pg(backup_age_hours=30))["backup_age"] == "fail"


def test_redis_hit_rate_fails_below_80() -> None:
    assert statuses(redis(hit_rate=0.75))["cache_hit_rate"] == "fail"


def test_redis_evictions_fail_above_100_per_min() -> None:
    assert statuses(redis(evictions_per_min=250))["evictions_per_min"] == "fail"


def test_redis_memory_warns_above_80() -> None:
    assert statuses(redis(memory_pct=85))["memory_use"] == "warn"


def test_clickhouse_slow_queries_fail_above_1000ms() -> None:
    assert statuses(clickhouse(query_p99_ms=1400))["query_p99"] == "fail"


def test_clickhouse_merge_backlog_warns_above_20() -> None:
    assert statuses(clickhouse(pending_merges=30))["pending_merges"] == "warn"


def test_druid_ingestion_lag_fails_above_600s() -> None:
    assert statuses(druid(ingestion_lag_s=900))["ingestion_lag"] == "fail"


def test_druid_unloaded_segments_fail_above_10() -> None:
    assert statuses(druid(unloaded_segments=12))["unloaded_segments"] == "fail"


def test_unknown_store_kind_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown store kind"):
        evaluate_store(DataStore(name="x", kind="mysql", metrics={}))


def test_store_status_rolls_up_fail_over_warn() -> None:
    findings = evaluate_store(pg(connection_saturation_pct=92, replication_lag_s=12))
    assert store_status(findings) == "failing"


def test_layer_summary_names_failing_stores() -> None:
    summary = layer_summary([pg(), redis(hit_rate=0.7), clickhouse()])
    assert summary["overall"] == "failing"
    assert summary["failing"] == ["redis-cache"]
    assert summary["per_store"]["pg-primary"] == "healthy"
