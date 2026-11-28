import pytest

from venmo.cache import RedisCache
from venmo.events import EventBus


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_event_publish_and_consume():
    bus = EventBus()
    bus.publish("payment.completed", "alice", {"amount": "10.00"})
    bus.publish("payment.completed", "bob", {"amount": "20.00"})
    seen = []
    delivered = bus.consume("payment.completed", "ledger-writer", seen.append)
    assert delivered == 2
    assert [e.key for e in seen] == ["alice", "bob"]
    assert bus.consume("payment.completed", "ledger-writer", seen.append) == 0


def test_event_offsets_are_per_consumer_group():
    bus = EventBus()
    bus.publish("payment.created", "alice", {"amount": "5.00"})
    assert bus.consume("payment.created", "group-a", lambda e: None) == 1
    assert bus.consume("payment.created", "group-b", lambda e: None) == 1


def test_event_partition_is_stable_per_key():
    assert EventBus.partition_for("alice") == EventBus.partition_for("alice")
    assert 0 <= EventBus.partition_for("alice") < 8


def test_failed_handler_goes_to_dead_letter():
    bus = EventBus()
    bus.publish("payment.completed", "alice", {"amount": "10.00"})

    def boom(event):
        raise RuntimeError("downstream unavailable")

    assert bus.consume("payment.completed", "risk-scorer", boom) == 0
    assert len(bus.dead_letter) == 1
    assert bus.dead_letter[0].error == "downstream unavailable"


def test_cache_set_get_and_expiry():
    clock = FakeClock()
    cache = RedisCache(clock=clock)
    cache.set("balance:alice", "120.00", ttl_seconds=30)
    assert cache.get("balance:alice") == "120.00"
    clock.now += 31
    assert cache.get("balance:alice") is None


def test_cache_miss_and_hit_rate():
    cache = RedisCache()
    assert cache.get("missing") is None
    cache.set("k", "v")
    assert cache.get("k") == "v"
    assert cache.hit_rate() == 0.5


def test_cache_incr():
    cache = RedisCache()
    assert cache.incr("attempts") == 1
    assert cache.incr("attempts", 4) == 5
