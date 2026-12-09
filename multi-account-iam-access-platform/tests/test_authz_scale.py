"""Tests for the distributed authorization decision service."""

from datetime import datetime, timedelta, timezone

import pytest

from iam_platform.authz_scale import (
    AuthzDecisionService,
    ConsistentHashRing,
    DecisionCache,
    DecisionLog,
)

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
SHARDS = ["shard-a", "shard-b", "shard-c"]


def make_service(shards=None, ttl=60):
    return AuthzDecisionService(shards or SHARDS, cache_ttl_seconds=ttl)


def test_ring_is_stable_and_spreads_keys():
    ring = ConsistentHashRing(SHARDS)
    assert ring.shard_for("alice:viewer:doc-1") == ring.shard_for("alice:viewer:doc-1")
    homes = {ring.shard_for(f"user-{i}:viewer:doc-{i}") for i in range(30)}
    assert len(homes) > 1  # keys spread across more than one shard


def test_ring_rejects_empty_shard_list():
    with pytest.raises(ValueError):
        ConsistentHashRing([])


def test_replica_is_a_different_shard():
    ring = ConsistentHashRing(SHARDS)
    for i in range(20):
        key = f"user-{i}:editor:doc-{i}"
        assert ring.replica_for(key) != ring.shard_for(key)


def test_write_and_check_allow():
    svc = make_service()
    home = svc.write_tuple("alice", "viewer", "doc-1")
    decision = svc.check("alice", "viewer", "doc-1", now=NOW)
    assert decision.allowed is True
    assert decision.shard == home
    assert decision.cached is False
    assert decision.reason == "tuple found on shard"


def test_check_denies_by_default_when_no_tuple():
    svc = make_service()
    decision = svc.check("mallory", "admin", "doc-1", now=NOW)
    assert decision.allowed is False
    assert decision.reason == "no tuple: deny by default"
    assert svc.metrics()["per_shard"][decision.shard]["denials"] == 1


def test_second_check_is_a_cache_hit():
    svc = make_service()
    svc.write_tuple("alice", "viewer", "doc-1")
    first = svc.check("alice", "viewer", "doc-1", now=NOW)
    second = svc.check("alice", "viewer", "doc-1", now=NOW)
    assert first.cached is False
    assert second.cached is True
    assert second.allowed is True
    assert second.latency_ms == 1
    assert svc.metrics()["cache_hits"] == 1


def test_cache_entry_expires_after_ttl():
    svc = make_service(ttl=60)
    svc.write_tuple("alice", "viewer", "doc-1")
    svc.check("alice", "viewer", "doc-1", now=NOW)
    later = NOW + timedelta(seconds=61)
    decision = svc.check("alice", "viewer", "doc-1", now=later)
    assert decision.cached is False
    assert decision.allowed is True


def test_cache_evict_expired_counts_entries():
    cache = DecisionCache(ttl_seconds=60)
    cache.put("a:viewer:x", True, NOW)
    cache.put("b:viewer:y", False, NOW)
    assert cache.evict_expired(NOW + timedelta(seconds=61)) == 2
    assert cache.size() == 0


def test_batch_check_groups_by_shard_and_answers_all():
    svc = make_service()
    svc.write_tuple("alice", "viewer", "doc-1")
    svc.write_tuple("bob", "editor", "doc-2")
    results = svc.check_batch([
        ("alice", "viewer", "doc-1"),
        ("bob", "editor", "doc-2"),
        ("mallory", "admin", "doc-3"),
    ], now=NOW)
    assert [r.allowed for r in results] == [True, True, False]
    assert svc.metrics()["total_checks"] == 3


def test_decision_log_partitions_by_key():
    log = DecisionLog(partitions=8)
    svc = make_service()
    svc.write_tuple("alice", "viewer", "doc-1")
    decision = svc.check("alice", "viewer", "doc-1", now=NOW)
    partition = log.partition_for("alice:viewer:doc-1")
    assert 0 <= partition < 8
    log.append("alice:viewer:doc-1", decision, NOW)
    assert len(log.records(partition)) == 1
    assert log.total() == 1


def test_service_logs_every_decision():
    svc = make_service()
    svc.write_tuple("alice", "viewer", "doc-1")
    svc.check("alice", "viewer", "doc-1", now=NOW)
    svc.check("mallory", "admin", "doc-1", now=NOW)
    assert svc.log.total() == 2
    logged = [r for p in range(8) for r in svc.log.records(p)]
    assert sorted(r["allowed"] for r in logged) == [False, True]


def test_tuple_is_replicated_to_two_shards():
    svc = make_service()
    svc.write_tuple("alice", "viewer", "doc-1")
    stored = sum(1 for s in SHARDS if svc.tuple_count(s) > 0)
    assert stored == 2  # primary + replica


def test_add_shard_rebalances_and_checks_still_work():
    svc = make_service()
    for i in range(30):
        svc.write_tuple(f"user-{i}", "viewer", f"doc-{i}")
    before = {i: svc.check(f"user-{i}", "viewer", f"doc-{i}", now=NOW).allowed
              for i in range(30)}
    assert all(before.values())
    moved = svc.add_shard("shard-d")
    assert moved > 0
    assert svc.shard_count() == 4
    assert svc.tuple_count("shard-d") > 0
    for i in range(30):
        assert svc.check(f"user-{i}", "viewer", f"doc-{i}",
                         now=NOW + timedelta(seconds=120)).allowed is True


def test_add_duplicate_shard_rejected():
    svc = make_service()
    with pytest.raises(ValueError):
        svc.add_shard("shard-a")


def test_metrics_report_hit_rate_and_p50():
    svc = make_service()
    svc.write_tuple("alice", "viewer", "doc-1")
    svc.check("alice", "viewer", "doc-1", now=NOW)
    svc.check("alice", "viewer", "doc-1", now=NOW)
    svc.check("mallory", "admin", "doc-1", now=NOW)
    metrics = svc.metrics()
    assert metrics["total_checks"] == 3
    assert metrics["cache_hits"] == 1
    assert metrics["cache_hit_rate"] == pytest.approx(1 / 3, abs=0.001)
    assert metrics["decisions_logged"] == 3
    assert metrics["per_shard"]["shard-a"]["p50_ms"] >= 1


def test_metrics_empty_service_is_zeroed():
    metrics = make_service().metrics()
    assert metrics["total_checks"] == 0
    assert metrics["cache_hit_rate"] == 0.0
    assert metrics["decisions_logged"] == 0
