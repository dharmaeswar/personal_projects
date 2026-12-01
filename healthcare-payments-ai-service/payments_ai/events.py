"""Kafka-style event log for the claim workflow.

Models the Kafka concepts the Waystar JD names — topics, partitions,
append-only records, consumer groups with committed offsets — in process,
so the workflow can be exercised and tested without a broker. A real
deployment would swap this class for a Kafka producer/consumer pair with
the same topic names and key scheme; the record shape is identical.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

TOPIC_CLAIM_RECEIVED = "claims.received.v1"
TOPIC_CLAIM_SCORED = "claims.scored.v1"
TOPIC_CLAIM_ADJUDICATED = "claims.adjudicated.v1"
TOPIC_CLAIM_EXPLAINED = "claims.explained.v1"


@dataclass
class EventRecord:
    topic: str
    partition: int
    offset: int
    key: str
    value: dict
    headers: dict[str, str] = field(default_factory=dict)


def partition_for_key(key: str, num_partitions: int) -> int:
    """Kafka's default murmur-style partitioner, approximated with SHA-256."""
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % num_partitions


class EventLog:
    """Append-only, partitioned event log with consumer-group offsets."""

    def __init__(self, num_partitions: int = 3) -> None:
        self.num_partitions = num_partitions
        self._topics: dict[str, dict[int, list[EventRecord]]] = {}
        self._offsets: dict[str, dict[int, int]] = {}

    def publish(self, topic: str, key: str, value: dict,
                headers: dict[str, str] | None = None) -> EventRecord:
        partition = partition_for_key(key, self.num_partitions)
        records = self._topics.setdefault(topic, {}).setdefault(partition, [])
        record = EventRecord(
            topic=topic,
            partition=partition,
            offset=len(records),
            key=key,
            value=value,
            headers=headers or {},
        )
        records.append(record)
        return record

    def poll(self, topic: str, group: str,
             max_records: int = 10) -> list[EventRecord]:
        """Read new records for a consumer group and commit the offsets."""
        committed = self._offsets.setdefault(group, {})
        out: list[EventRecord] = []
        for partition in sorted(self._topics.get(topic, {})):
            records = self._topics[topic][partition]
            start = committed.get(partition, 0)
            delivered = records[start:start + max_records]
            out.extend(delivered)
            if delivered:
                committed[partition] = delivered[-1].offset + 1
        return out

    def committed_offset(self, group: str, topic: str, partition: int) -> int:
        return self._offsets.get(group, {}).get(partition, 0)

    def topic_size(self, topic: str) -> int:
        return sum(
            len(records) for records in self._topics.get(topic, {}).values()
        )

    def replay(self, topic: str) -> list[EventRecord]:
        """All records on a topic in offset order (replay from the start)."""
        records = [
            record
            for partition in sorted(self._topics.get(topic, {}))
            for record in self._topics[topic][partition]
        ]
        records.sort(key=lambda r: (r.partition, r.offset))
        return records

    def to_jsonl(self, topic: str) -> str:
        return "\n".join(
            json.dumps(
                {
                    "topic": r.topic,
                    "partition": r.partition,
                    "offset": r.offset,
                    "key": r.key,
                    "value": r.value,
                },
                sort_keys=True,
            )
            for r in self.replay(topic)
        )
