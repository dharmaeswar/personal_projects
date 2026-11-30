"""End-to-end telemetry pipeline demo: produce synthetic network
telemetry to a Kafka-style topic, ingest it with validation and a
dead-letter list, transform it (dedupe, watermark, hourly windows),
load the windows into a partitioned warehouse, and print the
observability report.

All data is synthetic (seed 42). No Kafka, Spark, Flink, Kubernetes
or Elasticsearch service is called.
Run:  python run_telemetry_pipeline.py
"""

import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from messaging import BrokerCluster
from telemetry_pipeline import (TELEMETRY_TOPIC, generate_readings,
                                index_documents, ingest_batch, load_windows,
                                observe, produce_readings, transform)

READING_COUNT = 240
POISON_COUNT = 3


def build_cluster() -> BrokerCluster:
    zones = {"broker-1": "us-east-1a", "broker-2": "us-east-1b",
             "broker-3": "us-east-1c"}
    cluster = BrokerCluster(list(zones), zones)
    cluster.create_topic(TELEMETRY_TOPIC, partitions=6,
                         replication_factor=3, retention_hours=168)
    return cluster


def main() -> None:
    cluster = build_cluster()
    readings = generate_readings(READING_COUNT)
    produce_readings(cluster, TELEMETRY_TOPIC, readings)
    # Poison records: two malformed, one failing validation.
    cluster.produce(TELEMETRY_TOPIC, key="edge-00", value="{not json")
    cluster.produce(TELEMETRY_TOPIC, key="edge-00",
                    value='{"event_id": "bad-1", "device_id": "edge-00"}')
    cluster.produce(TELEMETRY_TOPIC, key="edge-00",
                    value='{"event_id": "bad-2", "device_id": "edge-00", '
                          '"interface": "ge-0/0/0", "event_time": 1764000000, '
                          '"bytes_in": -5, "bytes_out": 0, "packets_in": 0, '
                          '"packets_out": 0, "errors_in": 0, "drops_out": 0, '
                          '"cpu_pct": 10.0, "mem_pct": 40.0}')

    # First attempt consumes without committing (simulating a worker
    # crash before the offset commit); the second attempt re-delivers
    # the same batch. The transform dedupes by event id, so the
    # redelivery never double-counts.
    attempt1 = ingest_batch(cluster, TELEMETRY_TOPIC,
                            group="telemetry-pipeline",
                            max_records=READING_COUNT + POISON_COUNT,
                            commit=False)
    ingested = ingest_batch(cluster, TELEMETRY_TOPIC,
                            group="telemetry-pipeline",
                            max_records=READING_COUNT + POISON_COUNT)
    # A one-hour watermark covers this 40-minute replay window, so
    # nothing is late here; the late path is covered by tests.
    transformed = transform(attempt1.clean + ingested.clean,
                            watermark_seconds=3600)

    conn = sqlite3.connect(":memory:")
    written = load_windows(conn, transformed.windows)
    docs = index_documents(transformed.windows)
    report = observe(ingested, transformed,
                     cluster.total_lag(TELEMETRY_TOPIC, "telemetry-pipeline"))

    print(f"Produced: {READING_COUNT} readings + {POISON_COUNT} poison records")
    print(f"Consumed: {ingested.consumed} "
          f"({len(ingested.clean)} clean, "
          f"{len(ingested.dead_letter)} dead-lettered)")
    print(f"Duplicates dropped by transform: {transformed.duplicates}")
    print(f"Late readings (kept, flagged): {len(transformed.late)}")
    print(f"Windows built: {len(transformed.windows)}")
    print(f"Warehouse tables written: {written}")
    print(f"Search-index documents: {len(docs)}")
    print(f"Consumer lag after ingest: {report.metrics.consumer_lag}")
    print(f"Dead-letter rate: {report.metrics.dead_letter_rate:.2%}")
    if report.alerts:
        for alert in report.alerts:
            print(f"ALERT [{alert.severity}] {alert.rule}: {alert.detail}")
    else:
        print("Alerts: none")
    if ingested.dead_letter:
        print("Dead-letter reasons:")
        for item in ingested.dead_letter:
            print(f"  partition {item['partition']} offset {item['offset']}: "
                  f"{item['reason']}")


if __name__ == "__main__":
    main()
