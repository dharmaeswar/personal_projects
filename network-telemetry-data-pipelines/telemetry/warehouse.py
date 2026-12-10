"""Partitioned warehouse for telemetry aggregates.

Models a BigQuery-style warehouse: tables partitioned by event date,
clustered by device id, with a bytes-scanned cost model that shows how
partition pruning cuts query cost, plus a latest-state view per device.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

from .events import TelemetryEvent
from .transforms import WindowAggregate


class Warehouse:
    """Partitioned store: partition = event date, cluster = device id."""

    def __init__(self):
        self._partitions: dict[str, list[TelemetryEvent]] = defaultdict(list)
        self._gold: dict[tuple[str, int], WindowAggregate] = {}

    @staticmethod
    def partition_of(event_time: int) -> str:
        return datetime.fromtimestamp(event_time, tz=timezone.utc).strftime("%Y-%m-%d")

    def load(self, events: list[TelemetryEvent]) -> int:
        for ev in events:
            self._partitions[self.partition_of(ev.event_time)].append(ev)
        return len(events)

    def load_gold(self, aggregates: list[WindowAggregate]) -> int:
        for agg in aggregates:
            self._gold[(agg.device_id, agg.window_start)] = agg
        return len(aggregates)

    def partitions(self) -> list[str]:
        return sorted(self._partitions)

    def row_count(self) -> int:
        return sum(len(v) for v in self._partitions.values())

    def gold_row_count(self) -> int:
        return len(self._gold)

    def query_cost(self, device_id: str, date: str) -> dict[str, int]:
        """Bytes-scanned model: pruning to one partition + one device."""
        total_rows = self.row_count()
        pruned_rows = len([e for e in self._partitions.get(date, [])
                           if e.device_id == device_id])
        return {"scanned_rows": pruned_rows,
                "pruned_rows": total_rows - pruned_rows,
                "total_rows": total_rows}

    def latest_state(self, device_id: str) -> TelemetryEvent | None:
        latest: TelemetryEvent | None = None
        for rows in self._partitions.values():
            for ev in rows:
                if ev.device_id == device_id and (
                        latest is None or ev.event_time > latest.event_time):
                    latest = ev
        return latest

    def top_error_devices(self, limit: int = 5) -> list[tuple[str, int]]:
        totals: dict[str, int] = defaultdict(int)
        for agg in self._gold.values():
            totals[agg.device_id] += agg.errors
        return sorted(totals.items(), key=lambda kv: -kv[1])[:limit]
