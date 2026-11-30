"""Kafka-style streaming ingest for device telemetry.

The ingest stage reads JSON records from a topic on the in-memory
broker cluster (``messaging.BrokerCluster``), validates each record,
and splits the stream into clean readings and a dead-letter list.
Delivery is at-least-once: offsets are committed only after a batch
is processed, so an uncommitted batch is re-delivered on the next
poll — the transform stage dedupes by event id, so redelivery never
double-counts. No real Kafka broker is involved.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from messaging import BrokerCluster

from .events import TelemetryReading, validate_reading

TELEMETRY_TOPIC = "network-telemetry"


@dataclass
class IngestResult:
    """Outcome of one ingest batch."""

    clean: list[TelemetryReading] = field(default_factory=list)
    dead_letter: list[dict] = field(default_factory=list)  # raw + reason
    consumed: int = 0

    @property
    def dead_letter_rate(self) -> float:
        if self.consumed == 0:
            return 0.0
        return len(self.dead_letter) / self.consumed


def produce_readings(cluster: BrokerCluster, topic: str,
                     readings: list[TelemetryReading]) -> int:
    """Publish readings to a topic, keyed by device so one device's
    readings stay ordered within a partition."""
    for reading in readings:
        cluster.produce(topic, key=reading.device_id,
                        value=reading.to_json())
    return len(readings)


def ingest_batch(cluster: BrokerCluster, topic: str, group: str,
                 max_records: int = 50, commit: bool = True) -> IngestResult:
    """Consume one batch, validate every record, quarantine the bad ones.

    A record is dead-lettered (never dropped silently) when it is not
    valid JSON, is not a JSON object, or fails ``validate_reading``.
    """
    result = IngestResult()
    records = cluster.consume(topic, group, max_records=max_records,
                              commit=commit)
    result.consumed = len(records)
    for record in records:
        try:
            data = json.loads(record.value)
        except json.JSONDecodeError:
            result.dead_letter.append(
                {"offset": record.offset, "partition": record.partition,
                 "reason": "not valid JSON", "raw": record.value[:200]})
            continue
        if not isinstance(data, dict):
            result.dead_letter.append(
                {"offset": record.offset, "partition": record.partition,
                 "reason": "record is not a JSON object",
                 "raw": record.value[:200]})
            continue
        problems = validate_reading(data)
        if problems:
            result.dead_letter.append(
                {"offset": record.offset, "partition": record.partition,
                 "reason": "; ".join(problems), "raw": record.value[:200]})
            continue
        result.clean.append(TelemetryReading.from_json(record.value))
    return result
