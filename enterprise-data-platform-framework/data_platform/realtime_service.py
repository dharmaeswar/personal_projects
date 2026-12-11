"""Real-time data service layer: streaming log, key-value store, object
store, and a unified customer view served in real time.

Local stand-ins that name the AWS/Kafka services they mirror, following
the same honest-limits convention as the rest of this project:

- ``PartitionedLog`` mirrors Kafka: topics split into partitions, keyed
  routing, per-partition offsets, consumer groups with committed
  offsets and lag, and idempotent-producer de-duplication by event id.
- ``KeyValueStore`` mirrors DynamoDB: partition key + sort key items,
  conditional writes with optimistic-locking versions, TTL expiry, and
  partition queries.
- ``ObjectStore`` mirrors S3: bucket/key objects with prefix listing
  and versioning, used here as the raw-event archive.
- ``UnifiedCustomerView`` is the real-time web-service surface: product
  events stream in through the log, a consumer materializes one
  profile per customer into the key-value store, raw events are
  archived to the object store, and reads are served with freshness
  (SLA) and latency monitoring plus alerting on breach or lag.

Standard library only. All data is synthetic and seeded by callers; no
Kafka, DynamoDB, S3, or network service is actually called.
"""
from __future__ import annotations

import hashlib
import statistics
import time
from typing import Any, Dict, List, Optional, Tuple


def _partition_for(key: str, partitions: int) -> int:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % partitions


class PartitionedLog:
    """Kafka-style partitioned append-only log with consumer groups."""

    def __init__(self, partitions: int = 4):
        if partitions < 1:
            raise ValueError("partitions must be >= 1")
        self.partitions = partitions
        self._topics: Dict[str, List[List[Dict[str, Any]]]] = {}
        self._seen_event_ids: set = set()
        self._committed: Dict[Tuple[str, str], List[int]] = {}

    def create_topic(self, topic: str) -> None:
        self._topics.setdefault(topic, [[] for _ in range(self.partitions)])

    def produce(self, topic: str, key: str, value: Dict[str, Any],
                event_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Append a record; returns None for an idempotent duplicate."""
        self.create_topic(topic)
        if event_id is not None:
            if event_id in self._seen_event_ids:
                return None
            self._seen_event_ids.add(event_id)
        partition = _partition_for(key, self.partitions)
        records = self._topics[topic][partition]
        record = {"topic": topic, "partition": partition,
                  "offset": len(records), "key": key, "value": value,
                  "event_id": event_id}
        records.append(record)
        return record

    def poll(self, topic: str, group: str,
             max_records: int = 100) -> List[Dict[str, Any]]:
        """Read uncommitted records for a consumer group (no commit)."""
        self.create_topic(topic)
        committed = self._committed.setdefault(
            (topic, group), [0] * self.partitions)
        batch: List[Dict[str, Any]] = []
        for partition, records in enumerate(self._topics[topic]):
            start = committed[partition]
            batch.extend(records[start:start + max_records])
        batch.sort(key=lambda r: (r["partition"], r["offset"]))
        return batch[:max_records]

    def commit(self, topic: str, group: str,
               records: List[Dict[str, Any]]) -> None:
        committed = self._committed.setdefault(
            (topic, group), [0] * self.partitions)
        for record in records:
            p = record["partition"]
            committed[p] = max(committed[p], record["offset"] + 1)

    def lag(self, topic: str, group: str) -> int:
        """Total unconsumed records across partitions for a group."""
        self.create_topic(topic)
        committed = self._committed.get((topic, group),
                                        [0] * self.partitions)
        return sum(len(records) - committed[p]
                   for p, records in enumerate(self._topics[topic]))

    def size(self, topic: str) -> int:
        self.create_topic(topic)
        return sum(len(r) for r in self._topics[topic])


class ConditionalWriteError(Exception):
    """Raised when a version-checked write loses the race."""


class KeyValueStore:
    """DynamoDB-style partition/sort-key store with TTL and versions."""

    def __init__(self, clock=time.time):
        self._items: Dict[Tuple[str, str], Dict[str, Any]] = {}
        self._clock = clock

    def put(self, partition_key: str, sort_key: str,
            attributes: Dict[str, Any],
            expected_version: Optional[int] = None,
            ttl_seconds: Optional[float] = None) -> Dict[str, Any]:
        key = (partition_key, sort_key)
        existing = self._live(key)
        current_version = existing["_version"] if existing else 0
        if (expected_version is not None
                and expected_version != current_version):
            raise ConditionalWriteError(
                f"{key}: expected version {expected_version}, "
                f"found {current_version}")
        item = dict(attributes)
        item["_version"] = current_version + 1
        item["_expires_at"] = (self._clock() + ttl_seconds
                               if ttl_seconds else None)
        self._items[key] = item
        return dict(item)

    def _live(self, key: Tuple[str, str]) -> Optional[Dict[str, Any]]:
        item = self._items.get(key)
        if item is None:
            return None
        if item["_expires_at"] is not None and self._clock() >= item["_expires_at"]:
            del self._items[key]
            return None
        return item

    def get(self, partition_key: str,
            sort_key: str) -> Optional[Dict[str, Any]]:
        item = self._live((partition_key, sort_key))
        return dict(item) if item else None

    def query(self, partition_key: str,
              sort_prefix: str = "") -> List[Dict[str, Any]]:
        results = []
        for (pk, sk) in sorted(self._items):
            if pk == partition_key and sk.startswith(sort_prefix):
                item = self._live((pk, sk))
                if item:
                    results.append({"sort_key": sk, **item})
        return results


class ObjectStore:
    """S3-style bucket/key object store with versioning."""

    def __init__(self):
        self._objects: Dict[Tuple[str, str], List[bytes]] = {}

    def put_object(self, bucket: str, key: str, body: bytes) -> int:
        versions = self._objects.setdefault((bucket, key), [])
        versions.append(body)
        return len(versions)  # version number, starting at 1

    def get_object(self, bucket: str, key: str,
                   version: Optional[int] = None) -> Optional[bytes]:
        versions = self._objects.get((bucket, key))
        if not versions:
            return None
        if version is None:
            return versions[-1]
        if 1 <= version <= len(versions):
            return versions[version - 1]
        return None

    def list_objects(self, bucket: str, prefix: str = "") -> List[str]:
        return sorted(key for (b, key) in self._objects
                      if b == bucket and key.startswith(prefix))


class UnifiedCustomerView:
    """Real-time service: stream product events in, serve one profile.

    Events from several products (e.g. tax, accounting, credit) are
    produced to the log keyed by customer, consumed into a
    materialized profile in the key-value store, and archived raw to
    the object store. Reads report freshness against an SLA; lag or
    stale profiles raise alerts for on-call triage.
    """

    TOPIC = "customer-events"
    GROUP = "unified-view-materializer"
    BUCKET = "raw-customer-events"

    def __init__(self, partitions: int = 4, sla_seconds: float = 60.0,
                 clock=time.time):
        self.log = PartitionedLog(partitions=partitions)
        self.store = KeyValueStore(clock=clock)
        self.archive = ObjectStore()
        self.sla_seconds = sla_seconds
        self._clock = clock
        self._read_latencies_ms: List[float] = []
        self.alerts: List[Dict[str, Any]] = []
        self.stats = {"produced": 0, "duplicates_dropped": 0,
                      "materialized": 0, "reads": 0}

    def ingest(self, customer_id: str, product: str,
               attributes: Dict[str, Any], event_id: str) -> bool:
        """Produce one product event; False if it was a duplicate."""
        import json
        record = self.log.produce(
            self.TOPIC, key=customer_id, event_id=event_id,
            value={"customer_id": customer_id, "product": product,
                   "attributes": attributes,
                   "event_time": self._clock()})
        if record is None:
            self.stats["duplicates_dropped"] += 1
            return False
        self.stats["produced"] += 1
        self.archive.put_object(
            self.BUCKET,
            f"{product}/{customer_id}/{event_id}.json",
            json.dumps(record["value"], sort_keys=True).encode("utf-8"))
        return True

    def materialize(self, max_records: int = 500) -> int:
        """Consume pending events into per-customer profiles."""
        batch = self.log.poll(self.TOPIC, self.GROUP,
                              max_records=max_records)
        for record in batch:
            event = record["value"]
            customer_id = event["customer_id"]
            profile = self.store.get(customer_id, "PROFILE") or {}
            products = dict(profile.get("products", {}))
            products[event["product"]] = event["attributes"]
            self.store.put(customer_id, "PROFILE", {
                "customer_id": customer_id,
                "products": products,
                "last_event_time": event["event_time"],
                "last_product": event["product"],
            }, expected_version=profile.get("_version", 0))
            self.stats["materialized"] += 1
        if batch:
            self.log.commit(self.TOPIC, self.GROUP, batch)
        return len(batch)

    def get_customer(self, customer_id: str) -> Optional[Dict[str, Any]]:
        """Serve the unified profile with freshness/SLA reporting."""
        start = time.perf_counter()
        profile = self.store.get(customer_id, "PROFILE")
        self.stats["reads"] += 1
        self._read_latencies_ms.append(
            (time.perf_counter() - start) * 1000.0)
        if profile is None:
            return None
        age = self._clock() - profile["last_event_time"]
        fresh = age <= self.sla_seconds
        if not fresh:
            self.alerts.append({
                "type": "stale_profile", "customer_id": customer_id,
                "age_seconds": round(age, 3),
                "sla_seconds": self.sla_seconds})
        return {**profile, "fresh": fresh,
                "age_seconds": round(age, 3)}

    def health(self) -> Dict[str, Any]:
        """Monitoring snapshot: lag, latency percentiles, alerts."""
        lag = self.log.lag(self.TOPIC, self.GROUP)
        if lag > 0:
            self.alerts.append({"type": "consumer_lag", "lag": lag})
        lat = sorted(self._read_latencies_ms)
        def pct(p: float) -> Optional[float]:
            if not lat:
                return None
            idx = min(len(lat) - 1, int(round(p / 100.0 * (len(lat) - 1))))
            return round(lat[idx], 3)
        return {"consumer_lag": lag,
                "read_latency_ms": {"p50": pct(50), "p95": pct(95),
                                    "mean": (round(statistics.mean(lat), 3)
                                             if lat else None)},
                "stats": dict(self.stats),
                "alerts": list(self.alerts),
                "archived_objects": len(
                    self.archive.list_objects(self.BUCKET))}
