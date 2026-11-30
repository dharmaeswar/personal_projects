"""BigQuery-style warehouse and Bigtable-style profile store, in memory.

No GCP service is called. The warehouse models the BigQuery behaviour the
JD names — tables partitioned by event_date and clustered by campaign_id,
with a bytes-scanned cost model that shows what partitioning and
clustering save — and the Bigtable store models low-latency profile
lookups by row key (user_id) with column families.
"""
from __future__ import annotations

import json

# BigQuery on-demand pricing stand-in: $5 per TB scanned.
BYTES_PER_ROW = 1024
COST_PER_TB_USD = 5.0


class BigQueryTable:
    """A partitioned + clustered table. Partition: event_date. Cluster: campaign_id."""

    def __init__(self, name: str):
        self.name = name
        self._partitions: dict[str, list[dict]] = {}

    def insert(self, rows: list[dict]) -> int:
        for row in rows:
            self._partitions.setdefault(row["event_time"][:10], []).append(row)
        return len(rows)

    def row_count(self) -> int:
        return sum(len(v) for v in self._partitions.values())

    def partitions(self) -> list[str]:
        return sorted(self._partitions)

    def query(self, event_date: str | None = None,
              campaign_id: str | None = None) -> list[dict]:
        """Scan with partition pruning (and clustering within a partition)."""
        rows: list[dict] = []
        parts = [event_date] if event_date else self.partitions()
        for part in parts:
            for row in self._partitions.get(part, []):
                if campaign_id is None or row["campaign_id"] == campaign_id:
                    rows.append(row)
        return rows

    def scan_estimate(self, event_date: str | None = None,
                      campaign_id: str | None = None) -> dict:
        """Bytes scanned and cost, with vs without pruning — the BigQuery
        cost-optimisation story: partitioning, clustering, and query tuning."""
        total_rows = self.row_count()
        if event_date is None and campaign_id is None:
            scanned = total_rows
            pruned = 0
        else:
            scanned = len(self.query(event_date, campaign_id))
            pruned = total_rows - scanned
        bytes_scanned = scanned * BYTES_PER_ROW
        return {
            "rows_scanned": scanned,
            "rows_pruned": pruned,
            "bytes_scanned": bytes_scanned,
            "cost_usd": round(bytes_scanned / (1024 ** 4) * COST_PER_TB_USD, 6),
            "full_scan_cost_usd": round(
                total_rows * BYTES_PER_ROW / (1024 ** 4) * COST_PER_TB_USD, 6),
        }

    def backfill(self, event_date: str, rows: list[dict]) -> int:
        """Reprocess one partition when a fix lands — replaces it, never appends twice."""
        self._partitions[event_date] = list(rows)
        return len(rows)


class MaterializedView:
    """Latest event per user — the 'latest status' view marketing reads."""

    def __init__(self):
        self._latest: dict[str, dict] = {}

    def refresh(self, rows: list[dict]) -> int:
        for row in rows:
            user = row["user_id"]
            if user not in self._latest or row["event_time"] > self._latest[user]["event_time"]:
                self._latest[user] = row
        return len(self._latest)

    def get(self, user_id: str) -> dict | None:
        return self._latest.get(user_id)


class BigtableStore:
    """Low-latency profile store. Row key: user_id. Column families:
    profile: (first_seen, campaigns) and activity: (last_event, last_channel)."""

    def __init__(self):
        self._rows: dict[str, dict[str, dict[str, str]]] = {}

    def put_profile(self, user_id: str, first_seen: str, campaigns: list[str]) -> None:
        row = self._rows.setdefault(user_id, {})
        row["profile:first_seen"] = first_seen
        row["profile:campaigns"] = json.dumps(sorted(set(campaigns)))

    def put_activity(self, user_id: str, last_event: str, last_channel: str) -> None:
        row = self._rows.setdefault(user_id, {})
        row["activity:last_event"] = last_event
        row["activity:last_channel"] = last_channel

    def get(self, user_id: str) -> dict[str, str]:
        return dict(self._rows.get(user_id, {}))

    def scan_prefix(self, prefix: str) -> list[tuple[str, dict[str, str]]]:
        """Prefix scan on row keys, the Bigtable access pattern."""
        return [(k, dict(v)) for k, v in sorted(self._rows.items())
                if k.startswith(prefix)]

    def row_count(self) -> int:
        return len(self._rows)
