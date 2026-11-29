"""BigQuery-style warehouse: partitioned fact table and materialized view.

Mirrors the production layout without calling BigQuery:

- The fact table is partitioned by ``event_date`` and clustered by
  ``hub_code`` — the same partition/cluster choice the production table
  uses, so partition pruning and cost behaviour match.
- ``latest_status`` is the materialized view downstream teams read: the
  newest scan per shipment (event time, then event id as tie-break).
- ``backfill`` re-loads a date partition from source, the way a
  reprocessing run would after a schema fix or a late-arriving batch.
- Schema evolution: a new column lands with a default of ``None`` on old
  rows instead of failing the load.
"""

from __future__ import annotations

from collections import defaultdict

from .events import ScanEvent

DEFAULT_COLUMNS = (
    "event_id",
    "shipment_id",
    "hub_code",
    "scan_type",
    "event_ts",
    "weight_kg",
    "source_system",
)


class PartitionedTable:
    """A date-partitioned, hub-clustered fact table (in-memory BigQuery)."""

    def __init__(self):
        self.partitions: dict[str, list[dict]] = defaultdict(list)
        self.columns: list[str] = list(DEFAULT_COLUMNS)

    def _row(self, ev: ScanEvent) -> dict:
        row = ev.to_dict()
        for col in self.columns:
            row.setdefault(col, None)
        return {c: row.get(c) for c in self.columns}

    def insert(self, events: list[ScanEvent]) -> int:
        for ev in events:
            # A new extra field is a schema change: add the column, backfill
            # old rows with None, then load.
            for key in ev.extras:
                if key not in self.columns:
                    self.columns.append(key)
                    for rows in self.partitions.values():
                        for r in rows:
                            r[key] = None
            part = ev.event_ts.date().isoformat()
            self.partitions[part].append(self._row(ev))
        return len(events)

    def backfill(self, partition: str, events: list[ScanEvent]) -> int:
        """Replace one date partition entirely (reprocessing run)."""
        self.partitions[partition] = []
        count = 0
        for ev in events:
            if ev.event_ts.date().isoformat() != partition:
                continue
            self.partitions[partition].append(self._row(ev))
            count += 1
        return count

    def partition(self, date: str) -> list[dict]:
        return list(self.partitions.get(date, []))

    def total_rows(self) -> int:
        return sum(len(rows) for rows in self.partitions.values())

    def latest_status(self) -> dict[str, dict]:
        """Materialized view: newest scan per shipment.

        Ties on event time break on event id, so the view is deterministic.
        """
        best: dict[str, dict] = {}
        for rows in self.partitions.values():
            for row in rows:
                sid = row["shipment_id"]
                cur = best.get(sid)
                if cur is None or (row["event_ts"], row["event_id"]) > (
                    cur["event_ts"],
                    cur["event_id"],
                ):
                    best[sid] = row
        return best

    def scans_per_shipment(self) -> dict[str, int]:
        counts: dict[str, int] = defaultdict(int)
        for rows in self.partitions.values():
            for row in rows:
                counts[row["shipment_id"]] += 1
        return dict(counts)
