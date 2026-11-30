"""Tests for mocked KV and queue bindings."""

from workbench.bindings import Bindings, MockKV, MockQueue


class FakeClock:
    def __init__(self, now=1_000.0):
        self.now = now

    def __call__(self):
        return self.now


def test_kv_put_get_roundtrip():
    kv = MockKV()
    kv.put("user:1", "ada")
    assert kv.get("user:1") == "ada"


def test_kv_missing_key_returns_none():
    assert MockKV().get("nope") is None


def test_kv_ttl_expires():
    clock = FakeClock()
    kv = MockKV(clock=clock)
    kv.put("temp", "x", ttl_seconds=10)
    assert kv.get("temp") == "x"
    clock.now += 11
    assert kv.get("temp") is None


def test_kv_list_with_prefix():
    kv = MockKV()
    kv.put("user:1", "a")
    kv.put("user:2", "b")
    kv.put("order:1", "c")
    assert kv.list("user:") == ["user:1", "user:2"]
    assert kv.list() == ["order:1", "user:1", "user:2"]


def test_kv_delete():
    kv = MockKV()
    kv.put("k", "v")
    assert kv.delete("k") is True
    assert kv.get("k") is None
    assert kv.delete("k") is False


def test_queue_fifo_order():
    q = MockQueue()
    q.send("first")
    q.send("second")
    assert q.receive()["body"] == "first"
    assert q.receive()["body"] == "second"
    assert q.receive() is None


def test_queue_nack_retries_then_dead_letters():
    q = MockQueue(max_deliveries=2)
    q.send("poison")
    msg = q.receive()
    q.nack(msg)
    msg = q.receive()
    q.nack(msg)
    assert q.depth() == 0
    assert len(q.dead_letter) == 1
    assert q.dead_letter[0]["body"] == "poison"


def test_bindings_container_creates_namespaces():
    b = Bindings(vars={"ENV": "dev"})
    assert b.kv_namespace("CACHE").get("x") is None
    assert b.queue("TASKS").depth() == 0
    assert b.vars["ENV"] == "dev"
