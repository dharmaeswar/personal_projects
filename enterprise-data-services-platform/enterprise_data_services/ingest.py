"""Batch and streaming ingest.

Batch: rows land in a bronze Parquet table, append-only, partitioned by
event date (Spark: ``df.write.partitionBy("event_date").parquet(...)``).
Streaming: an in-memory consumer models the Kafka produce / poll / commit
pattern — a polled batch is re-delivered until it is committed, so delivery
is at-least-once and a crash never silently drops events.
"""

import pandas as pd


def to_frame(rows):
    return pd.DataFrame(rows)


def write_bronze(df, path):
    """Append-only bronze write. The caller adds ``event_date`` first."""
    df.to_parquet(path, index=False)


def write_partitioned(df, path):
    """Partitioned Parquet write (Spark: partitionBy("event_date"))."""
    out = df.copy()
    out["event_date"] = pd.to_datetime(out["event_ts"]).dt.date.astype(str)
    out.to_parquet(path, index=False, partition_cols=["event_date"])


class StreamingConsumer:
    """Kafka-style consumer over an in-memory event list.

    ``poll`` returns the next batch (or the same uncommitted batch again);
    ``commit`` advances the offset past the batch. Nothing is acknowledged
    before it is processed, so an uncommitted batch is re-delivered.
    """

    def __init__(self, events):
        self._events = list(events)
        self._offset = 0
        self._pending = []

    def poll(self, batch_size=50):
        if self._pending:
            return list(self._pending)
        batch = self._events[self._offset : self._offset + batch_size]
        self._pending = list(batch)
        return list(batch)

    def commit(self):
        self._offset += len(self._pending)
        self._pending = []

    @property
    def offset(self):
        return self._offset

    @property
    def done(self):
        return self._offset >= len(self._events) and not self._pending
