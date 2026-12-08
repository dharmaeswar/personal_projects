"""Signify Health data-flow engine: ingest, stream, transform, load.

Standard-library only. The broker is an in-memory model of Kafka
semantics (topics, partitions keyed by patient id, offsets, consumer
groups, dead-letter queue); SQLite stands in for Postgres; the REST
client is simulated in-process. Nothing here calls a real cloud,
Kafka cluster, or EHR system.
"""

__all__ = ["broker", "sources", "ehr", "quality", "transform", "monitoring", "pipeline"]
