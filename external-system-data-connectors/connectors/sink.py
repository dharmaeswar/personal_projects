"""Iceberg-style partitioned table sink: schema evolution, partition
pruning on read, and an append-only snapshot history.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Snapshot:
    snapshot_id: int
    rows_added: int
    partitions_touched: list[str]


class IcebergTable:
    """A table partitioned by one column, with evolving schema."""

    def __init__(self, name: str, schema: list[tuple[str, str]], partition_field: str):
        self.name = name
        self.schema = list(schema)  # [(field, type)]
        self.partition_field = partition_field
        if partition_field not in dict(schema):
            raise ValueError(f"partition field {partition_field!r} not in schema")
        self._partitions: dict[str, list[dict]] = {}
        self.snapshots: list[Snapshot] = []
        self._next_snapshot = 1

    def add_column(self, field: str, type_name: str) -> None:
        """Schema evolution: new columns default to None on old rows."""
        if field in dict(self.schema):
            raise ValueError(f"column {field!r} already exists")
        self.schema.append((field, type_name))

    def write(self, rows: list[dict]) -> Snapshot:
        touched: list[str] = []
        for row in rows:
            for field_name, _ in self.schema:
                row.setdefault(field_name, None)
            partition = str(row[self.partition_field])
            self._partitions.setdefault(partition, []).append(dict(row))
            if partition not in touched:
                touched.append(partition)
        snapshot = Snapshot(
            snapshot_id=self._next_snapshot,
            rows_added=len(rows),
            partitions_touched=sorted(touched),
        )
        self._next_snapshot += 1
        self.snapshots.append(snapshot)
        return snapshot

    def query(self, partition: str | None = None) -> tuple[list[dict], int]:
        """Read with partition pruning; returns (rows, partitions_scanned)."""
        if partition is not None:
            return list(self._partitions.get(partition, [])), 1
        rows = [r for part in self._partitions.values() for r in part]
        return rows, len(self._partitions)

    @property
    def row_count(self) -> int:
        return sum(len(p) for p in self._partitions.values())

    @property
    def partitions(self) -> list[str]:
        return sorted(self._partitions)
