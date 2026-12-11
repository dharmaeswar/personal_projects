"""Tests for the real-time data service layer (Intuit Data Platform update)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from data_platform.realtime_service import (  # noqa: E402
    ConditionalWriteError,
    KeyValueStore,
    ObjectStore,
    PartitionedLog,
    UnifiedCustomerView,
)


class FakeClock:
    def __init__(self, now=1_000_000.0):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


# --- PartitionedLog (Kafka stand-in) ---

def test_same_key_routes_to_same_partition_in_order():
    log = PartitionedLog(partitions=8)
    offsets = [log.produce("t", "cust-1", {"n": n})["offset"]
               for n in range(5)]
    assert offsets == [0, 1, 2, 3, 4]
    partitions = {log.produce("t", "cust-1", {})["partition"]}
    assert len(partitions) == 1


def test_idempotent_producer_drops_duplicate_event_ids():
    log = PartitionedLog()
    assert log.produce("t", "k", {"v": 1}, event_id="e1") is not None
    assert log.produce("t", "k", {"v": 1}, event_id="e1") is None
    assert log.size("t") == 1


def test_consumer_group_offsets_and_lag():
    log = PartitionedLog(partitions=2)
    for n in range(6):
        log.produce("t", f"cust-{n}", {"n": n})
    assert log.lag("t", "g1") == 6
    batch = log.poll("t", "g1", max_records=4)
    assert len(batch) == 4
    assert log.lag("t", "g1") == 6  # poll alone does not commit
    log.commit("t", "g1", batch)
    assert log.lag("t", "g1") == 2
    rest = log.poll("t", "g1")
    log.commit("t", "g1", rest)
    assert log.lag("t", "g1") == 0
    assert log.lag("t", "other-group") == 6  # groups are independent


# --- KeyValueStore (DynamoDB stand-in) ---

def test_put_get_and_version_increments():
    store = KeyValueStore(clock=FakeClock())
    item = store.put("cust-1", "PROFILE", {"name": "A"})
    assert item["_version"] == 1
    item = store.put("cust-1", "PROFILE", {"name": "B"},
                     expected_version=1)
    assert item["_version"] == 2
    assert store.get("cust-1", "PROFILE")["name"] == "B"


def test_conditional_write_rejects_stale_version():
    store = KeyValueStore(clock=FakeClock())
    store.put("cust-1", "PROFILE", {"name": "A"})
    try:
        store.put("cust-1", "PROFILE", {"name": "B"}, expected_version=0)
        raise AssertionError("expected ConditionalWriteError")
    except ConditionalWriteError:
        pass
    assert store.get("cust-1", "PROFILE")["name"] == "A"


def test_ttl_expiry_and_partition_query():
    clock = FakeClock()
    store = KeyValueStore(clock=clock)
    store.put("cust-1", "SESSION#1", {"token": "x"}, ttl_seconds=30)
    store.put("cust-1", "PROFILE", {"name": "A"})
    assert store.get("cust-1", "SESSION#1") is not None
    clock.advance(31)
    assert store.get("cust-1", "SESSION#1") is None
    rows = store.query("cust-1")
    assert [r["sort_key"] for r in rows] == ["PROFILE"]


# --- ObjectStore (S3 stand-in) ---

def test_object_versioning_and_prefix_listing():
    store = ObjectStore()
    assert store.put_object("b", "tax/c1/e1.json", b"v1") == 1
    assert store.put_object("b", "tax/c1/e1.json", b"v2") == 2
    store.put_object("b", "credit/c1/e2.json", b"x")
    assert store.get_object("b", "tax/c1/e1.json") == b"v2"
    assert store.get_object("b", "tax/c1/e1.json", version=1) == b"v1"
    assert store.list_objects("b", prefix="tax/") == ["tax/c1/e1.json"]
    assert store.get_object("b", "missing") is None


# --- UnifiedCustomerView (real-time service) ---

def make_view(clock=None):
    return UnifiedCustomerView(partitions=4, sla_seconds=60.0,
                               clock=clock or FakeClock())


def test_unified_view_merges_products_per_customer():
    view = make_view()
    view.ingest("cust-1", "tax", {"filed": True}, event_id="e1")
    view.ingest("cust-1", "accounting", {"invoices": 3}, event_id="e2")
    view.ingest("cust-2", "credit", {"score_band": "good"}, event_id="e3")
    assert view.materialize() == 3
    profile = view.get_customer("cust-1")
    assert profile["products"] == {"tax": {"filed": True},
                                   "accounting": {"invoices": 3}}
    assert profile["fresh"] is True
    assert view.get_customer("cust-2")["products"]["credit"][
        "score_band"] == "good"
    assert view.get_customer("nobody") is None


def test_duplicate_events_never_double_apply():
    view = make_view()
    assert view.ingest("cust-1", "tax", {"filed": True}, "e1") is True
    assert view.ingest("cust-1", "tax", {"filed": True}, "e1") is False
    assert view.materialize() == 1
    assert view.stats["duplicates_dropped"] == 1
    assert view.get_customer("cust-1")["_version"] == 1


def test_later_event_updates_only_its_product():
    view = make_view()
    view.ingest("cust-1", "tax", {"filed": False}, "e1")
    view.ingest("cust-1", "accounting", {"invoices": 1}, "e2")
    view.materialize()
    view.ingest("cust-1", "tax", {"filed": True}, "e3")
    view.materialize()
    profile = view.get_customer("cust-1")
    assert profile["products"]["tax"] == {"filed": True}
    assert profile["products"]["accounting"] == {"invoices": 1}
    assert profile["_version"] == 3


def test_raw_events_archived_to_object_store():
    view = make_view()
    view.ingest("cust-1", "tax", {"filed": True}, "e1")
    view.ingest("cust-1", "credit", {"score_band": "good"}, "e2")
    keys = view.archive.list_objects(view.BUCKET)
    assert keys == ["credit/cust-1/e2.json", "tax/cust-1/e1.json"]
    body = view.archive.get_object(view.BUCKET, "tax/cust-1/e1.json")
    assert b'"filed": true' in body


def test_stale_profile_breaches_sla_and_alerts():
    clock = FakeClock()
    view = make_view(clock)
    view.ingest("cust-1", "tax", {"filed": True}, "e1")
    view.materialize()
    clock.advance(61)
    profile = view.get_customer("cust-1")
    assert profile["fresh"] is False
    assert profile["age_seconds"] == 61.0
    assert view.alerts[-1]["type"] == "stale_profile"


def test_health_reports_lag_latency_and_stats():
    view = make_view()
    for n in range(10):
        view.ingest(f"cust-{n}", "tax", {"filed": True}, f"e{n}")
    health = view.health()
    assert health["consumer_lag"] == 10
    assert health["alerts"][-1] == {"type": "consumer_lag", "lag": 10}
    view.materialize()
    for n in range(10):
        view.get_customer(f"cust-{n}")
    health = view.health()
    assert health["consumer_lag"] == 0
    assert health["read_latency_ms"]["p50"] is not None
    assert health["read_latency_ms"]["p95"] >= health[
        "read_latency_ms"]["p50"]
    assert health["stats"]["materialized"] == 10
    assert health["archived_objects"] == 10


def test_seeded_scale_run_stays_consistent():
    view = make_view()
    products = ["tax", "accounting", "credit"]
    for n in range(300):
        view.ingest(f"cust-{n % 50}", products[n % 3],
                    {"seq": n}, event_id=f"evt-{n}")
    assert view.materialize(max_records=1000) == 300
    for c in range(50):
        profile = view.get_customer(f"cust-{c}")
        assert set(profile["products"]) == set(products)
    assert view.health()["consumer_lag"] == 0
