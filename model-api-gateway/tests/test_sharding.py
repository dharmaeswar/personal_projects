"""Tests for gateway.sharding — consistent-hash ring, shard router, fan-out."""

import threading
import time

from gateway.sharding import ConsistentHashRing, ShardRouter, fan_out


def _keys(n):
    return [f"api-key-{i:05d}" for i in range(n)]


def test_empty_ring_routes_to_none():
    ring = ConsistentHashRing()
    assert ring.shard_for("anything") is None
    assert ring.shards() == []


def test_same_key_always_same_shard():
    ring = ConsistentHashRing(["s1", "s2", "s3", "s4"])
    for key in _keys(200):
        assert ring.shard_for(key) == ring.shard_for(key)


def test_distribution_is_roughly_even():
    ring = ConsistentHashRing(["s1", "s2", "s3", "s4"])
    counts = ring.distribution(_keys(4000))
    assert sorted(counts) == ["s1", "s2", "s3", "s4"]
    # Each shard should hold roughly a quarter of the keys (within 10 points).
    for count in counts.values():
        assert 750 <= count <= 1250, counts


def test_adding_a_shard_moves_only_keys_to_the_new_shard():
    ring = ConsistentHashRing(["s1", "s2", "s3", "s4"])
    keys = _keys(2000)
    before = {key: ring.shard_for(key) for key in keys}
    ring.add_shard("s5")
    moved = ring.moved_keys(keys, before)
    assert moved, "adding a shard should move some keys"
    # Every moved key now lives on the new shard; nothing moved between old shards.
    assert all(ring.shard_for(key) == "s5" for key in moved)
    assert len(moved) < len(keys) // 2, f"moved {len(moved)} of {len(keys)}"


def test_removing_a_shard_moves_only_its_own_keys():
    ring = ConsistentHashRing(["s1", "s2", "s3", "s4"])
    keys = _keys(2000)
    before = {key: ring.shard_for(key) for key in keys}
    ring.remove_shard("s2")
    moved = ring.moved_keys(keys, before)
    assert moved, "removing a shard should move its keys"
    assert all(before[key] == "s2" for key in moved)
    assert all(ring.shard_for(key) != "s2" for key in moved)
    assert len(moved) < len(keys) // 2, f"moved {len(moved)} of {len(keys)}"


def test_add_then_remove_restores_assignments():
    ring = ConsistentHashRing(["s1", "s2", "s3"])
    keys = _keys(500)
    before = {key: ring.shard_for(key) for key in keys}
    ring.add_shard("s4")
    ring.remove_shard("s4")
    assert ring.moved_keys(keys, before) == []


def test_add_duplicate_shard_is_a_noop():
    ring = ConsistentHashRing(["s1", "s2"])
    assert ring.add_shard("s1") == 0
    assert ring.shards() == ["s1", "s2"]


def test_remove_unknown_shard_is_a_noop():
    ring = ConsistentHashRing(["s1", "s2"])
    assert ring.remove_shard("s9") == 0
    assert ring.shards() == ["s1", "s2"]


def test_router_counts_requests_and_flags_hot_shards():
    ring = ConsistentHashRing(["s1", "s2"])
    router = ShardRouter(ring)
    for key in _keys(100):
        assert router.route(key) in ("s1", "s2")
    assert sum(router.requests.values()) == 100
    assert router.hot_shards(1) == ["s1", "s2"]
    assert router.hot_shards(10_000) == []


def test_router_counts_unrouted_when_ring_empty():
    router = ShardRouter(ConsistentHashRing())
    assert router.route("k") is None
    assert router.unrouted == 1


def test_fan_out_returns_all_results():
    report = fan_out(_keys(20), lambda k: k.upper(), timeout_s=5.0)
    assert len(report["results"]) == 20
    assert report["errors"] == {}
    assert report["timed_out"] == []
    assert report["results"]["api-key-00003"] == "API-KEY-00003"


def test_fan_out_records_handler_errors_without_stopping_others():
    def handler(key):
        if key.endswith("00007"):
            raise ValueError("bad key")
        return key

    report = fan_out(_keys(10), handler, timeout_s=5.0)
    assert len(report["results"]) == 9
    assert report["errors"] == {"api-key-00007": "bad key"}
    assert report["timed_out"] == []


def test_fan_out_times_out_slow_keys_but_keeps_fast_results():
    def handler(key):
        if key.endswith("00002"):
            time.sleep(10)
        return key

    started = time.monotonic()
    report = fan_out(_keys(10), handler, timeout_s=1.0, max_workers=10)
    elapsed = time.monotonic() - started
    assert report["timed_out"] == ["api-key-00002"]
    assert len(report["results"]) == 9
    assert elapsed < 5.0, f"batch deadline did not bound the run: {elapsed:.1f}s"


def test_concurrent_routing_is_thread_safe():
    ring = ConsistentHashRing(["s1", "s2", "s3", "s4"])
    router = ShardRouter(ring)
    keys = _keys(400)

    def work():
        for _ in range(25):
            for key in keys:
                router.route(key)

    threads = [threading.Thread(target=work) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(router.requests.values()) == 4 * 25 * 400
    assert router.unrouted == 0
