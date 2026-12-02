"""Data and caching layer health for a multi-region SaaS platform
(Konnect-style): PostgreSQL, Redis, ClickHouse and Druid each get
their own checks, because each one fails differently -- Postgres
runs out of connections or falls behind on replication, Redis
evicts hot keys when memory fills, ClickHouse falls behind on
merges, Druid falls behind on ingestion. All inputs are synthetic
demo snapshots; nothing here connects to a real database.
"""

from __future__ import annotations

from dataclasses import dataclass, field

STORE_KINDS = ("postgresql", "redis", "clickhouse", "druid")


@dataclass
class DataStore:
    """One data store's observed metrics over the current window."""

    name: str
    kind: str  # "postgresql", "redis", "clickhouse" or "druid"
    metrics: dict


@dataclass
class Finding:
    """One check result for one store."""

    store: str
    check: str
    status: str  # "pass", "warn" or "fail"
    detail: str


def _finding(store: str, check: str, value: float, warn_at: float, fail_at: float, unit: str, higher_is_worse: bool = True) -> Finding:
    """One threshold check: fail above fail_at, warn above warn_at.

    When higher_is_worse is False the direction flips (used for
    cache hit rate, where a low value is the problem).
    """
    if higher_is_worse:
        status = "fail" if value > fail_at else ("warn" if value > warn_at else "pass")
    else:
        status = "fail" if value < fail_at else ("warn" if value < warn_at else "pass")
    return Finding(
        store=store,
        check=check,
        status=status,
        detail=f"{check} is {value}{unit} (warn above {warn_at}{unit}, fail above {fail_at}{unit})"
        if higher_is_worse
        else f"{check} is {value}{unit} (warn below {warn_at}{unit}, fail below {fail_at}{unit})",
    )


def evaluate_store(store: DataStore) -> list[Finding]:
    """Run the per-kind checks for one store; returns one finding per check.

    PostgreSQL: connection saturation, replication lag, backup age.
    Redis: cache hit rate, evictions per minute, memory use.
    ClickHouse: query p99 latency, pending merges.
    Druid: ingestion lag, unloaded segments.
    """
    if store.kind not in STORE_KINDS:
        raise ValueError(f"unknown store kind {store.kind!r}; expected one of {STORE_KINDS}")
    m = store.metrics
    if store.kind == "postgresql":
        return [
            _finding(store.name, "connection_saturation", m["connection_saturation_pct"], 70, 85, "%"),
            _finding(store.name, "replication_lag", m["replication_lag_s"], 5, 30, "s"),
            _finding(store.name, "backup_age", m["backup_age_hours"], 12, 24, "h"),
        ]
    if store.kind == "redis":
        return [
            _finding(store.name, "cache_hit_rate", m["hit_rate"], 0.9, 0.8, "", higher_is_worse=False),
            _finding(store.name, "evictions_per_min", m["evictions_per_min"], 10, 100, "/min"),
            _finding(store.name, "memory_use", m["memory_pct"], 80, 90, "%"),
        ]
    if store.kind == "clickhouse":
        return [
            _finding(store.name, "query_p99", m["query_p99_ms"], 500, 1000, "ms"),
            _finding(store.name, "pending_merges", m["pending_merges"], 20, 50, ""),
        ]
    return [
        _finding(store.name, "ingestion_lag", m["ingestion_lag_s"], 120, 600, "s"),
        _finding(store.name, "unloaded_segments", m["unloaded_segments"], 0, 10, ""),
    ]


def store_status(findings: list[Finding]) -> str:
    """Roll findings into one status: any fail -> failing, any warn -> degraded."""
    if any(f.status == "fail" for f in findings):
        return "failing"
    if any(f.status == "warn" for f in findings):
        return "degraded"
    return "healthy"


def layer_summary(stores: list[DataStore]) -> dict:
    """Evaluate every store and summarise the whole data layer."""
    per_store: dict[str, str] = {}
    failing: list[str] = []
    for store in stores:
        status = store_status(evaluate_store(store))
        per_store[store.name] = status
        if status == "failing":
            failing.append(store.name)
    overall = "failing" if failing else (
        "degraded" if "degraded" in per_store.values() else "healthy"
    )
    return {"overall": overall, "per_store": per_store, "failing": failing}
