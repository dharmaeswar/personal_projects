"""Open lakehouse foundation with governance controls.

Models the table layer of an open lakehouse the way Instacart's Data
Governance and Foundations team describes it: tables in an open format
(Apache Iceberg / Delta Lake / Hudi), a catalog and metadata service,
snapshot-based time travel, partition pruning, and governance controls
(column-level access, masking, legal hold) enforced on every scan —
plus per-engine compute-cost tracking, the cost-efficiency half of the
job.

Local simulation, standard library only: tables are in-memory metadata
plus synthetic rows; there is no real Iceberg catalog, Parquet file,
Trino cluster, or Spark job here. The point is the control logic —
schema evolution rules, snapshot lineage, access enforcement, pruning
arithmetic, and cost accounting — tested end to end.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from .access import AccessEvaluator, AccessRequest
from .catalog import Column, Dataset
from .classify import CONFIDENTIAL, RESTRICTED
from .masking import mask_value

FORMATS = ("iceberg", "delta", "hudi")
ENGINES = ("trino", "spark", "flink")

# USD per GiB scanned, per engine (illustrative platform rates).
COST_PER_GIB = {"trino": 0.005, "spark": 0.004, "flink": 0.006}

# A table whose files average below this size is a compaction candidate.
SMALL_FILE_BYTES = 8 * 1024 * 1024
MAX_FILES_BEFORE_COMPACTION = 50

# int -> bigint is the only widening this model allows.
WIDENING = {"int": "bigint", "float": "double"}


@dataclass
class DataFile:
    """One data file belonging to a snapshot, with partition values."""

    path: str
    partition: Dict[str, str]
    row_count: int
    size_bytes: int
    snapshot_id: int


@dataclass
class Snapshot:
    """One immutable table version: files added, rows changed, lineage."""

    snapshot_id: int
    parent_id: Optional[int]
    engine: str
    rows_added: int
    rows_deleted: int
    files: List[DataFile] = field(default_factory=list)
    note: str = ""


@dataclass
class LakehouseTable:
    """A governed table in the open lakehouse."""

    name: str
    namespace: str
    table_format: str
    owner_team: str
    partition_columns: List[str] = field(default_factory=list)
    columns: List[Column] = field(default_factory=list)
    retention_days: int = 365
    legal_hold: bool = False
    snapshots: List[Snapshot] = field(default_factory=list)
    schema_history: List[str] = field(default_factory=list)

    def column(self, name: str) -> Column:
        for col in self.columns:
            if col.name == name:
                return col
        raise KeyError(f"table {self.name!r} has no column {name!r}")

    def column_names(self) -> List[str]:
        return [c.name for c in self.columns]

    @property
    def current_snapshot(self) -> Optional[Snapshot]:
        return self.snapshots[-1] if self.snapshots else None

    def commit_snapshot(self, engine: str, files: Sequence[DataFile],
                        rows_added: int, rows_deleted: int,
                        note: str = "") -> Snapshot:
        if engine not in ENGINES:
            raise ValueError(f"unknown engine {engine!r}; expected one of {ENGINES}")
        snapshot_id = len(self.snapshots) + 1
        parent_id = self.snapshots[-1].snapshot_id if self.snapshots else None
        snapshot = Snapshot(
            snapshot_id=snapshot_id,
            parent_id=parent_id,
            engine=engine,
            rows_added=rows_added,
            rows_deleted=rows_deleted,
            files=list(files),
            note=note,
        )
        for f in snapshot.files:
            f.snapshot_id = snapshot_id
        self.snapshots.append(snapshot)
        return snapshot

    def evolve_schema(self, add_columns: Sequence[Column] = (),
                      widen: Optional[Dict[str, str]] = None) -> None:
        """Schema evolution: add columns, or widen a type. Nothing else.

        Dropping or narrowing a column is rejected — a governed lakehouse
        never silently loses data or truncates values on a schema change.
        """
        widen = widen or {}
        for name, new_type in widen.items():
            col = self.column(name)
            if new_type == col.dtype:
                continue
            if WIDENING.get(col.dtype) != new_type:
                raise ValueError(
                    f"cannot change {name!r} from {col.dtype!r} to {new_type!r}: "
                    "only int -> bigint and float -> double widening is allowed"
                )
            col.dtype = new_type
            self.schema_history.append(f"widened {name} to {new_type}")
        for col in add_columns:
            if col.name in self.column_names():
                raise ValueError(f"column {col.name!r} already exists in {self.name!r}")
            self.columns.append(col)
            self.schema_history.append(f"added column {col.name} ({col.dtype})")

    def read_snapshot(self, snapshot_id: int) -> Snapshot:
        for snap in self.snapshots:
            if snap.snapshot_id == snapshot_id:
                return snap
        raise KeyError(f"table {self.name!r} has no snapshot {snapshot_id}")

    def files_for_partition(self, partition_filter: Dict[str, str],
                            snapshot_id: Optional[int] = None) -> List[DataFile]:
        """Partition pruning: only files whose partition values match."""
        snap = self.current_snapshot if snapshot_id is None else self.read_snapshot(snapshot_id)
        if snap is None:
            return []
        return [
            f for f in snap.files
            if all(f.partition.get(k) == v for k, v in partition_filter.items())
        ]

    def as_dataset(self) -> Dataset:
        """The same table as a governance Dataset, for access evaluation."""
        return Dataset(
            name=self.name,
            owner_team=self.owner_team,
            system="S3",
            retention_days=self.retention_days,
            legal_hold=self.legal_hold,
            columns=list(self.columns),
        )


class LakehouseCatalog:
    """Registry of governed lakehouse tables, keyed by table name."""

    def __init__(self) -> None:
        self._tables: Dict[str, LakehouseTable] = {}

    def register(self, table: LakehouseTable) -> None:
        if table.table_format not in FORMATS:
            raise ValueError(f"unknown format {table.table_format!r}; expected one of {FORMATS}")
        if table.name in self._tables:
            raise ValueError(f"table {table.name!r} is already registered")
        for col in table.partition_columns:
            if col not in table.column_names():
                raise ValueError(f"partition column {col!r} is not a column of {table.name!r}")
        self._tables[table.name] = table

    def get(self, name: str) -> LakehouseTable:
        return self._tables[name]

    def names(self) -> List[str]:
        return sorted(self._tables)

    def all(self) -> List[LakehouseTable]:
        return [self._tables[n] for n in self.names()]

    def __len__(self) -> int:
        return len(self._tables)


@dataclass
class ScanResult:
    allowed: bool
    reason: str
    masked: bool = False
    files_scanned: int = 0
    files_pruned: int = 0
    rows_returned: int = 0
    data_scanned_gib: float = 0.0
    cost_usd: float = 0.0
    rows: List[Dict[str, object]] = field(default_factory=list)


class GovernedScanner:
    """Runs governed scans: access is enforced before any data is read."""

    def __init__(self, catalog: LakehouseCatalog) -> None:
        self.catalog = catalog

    def scan(self, role: str, purpose: str, table_name: str,
             columns: List[str], engine: str = "trino",
             partition_filter: Optional[Dict[str, str]] = None,
             snapshot_id: Optional[int] = None) -> ScanResult:
        if engine not in ENGINES:
            raise ValueError(f"unknown engine {engine!r}; expected one of {ENGINES}")
        table = self.catalog.get(table_name)
        evaluator = AccessEvaluator(self._as_catalog(table))
        decision = evaluator.evaluate(AccessRequest(
            role=role, purpose=purpose, dataset=table_name, columns=columns))
        if not decision.allowed:
            return ScanResult(allowed=False, reason=decision.reason)

        files = table.files_for_partition(partition_filter or {}, snapshot_id)
        if snapshot_id is None:
            snap = table.current_snapshot
        else:
            snap = table.read_snapshot(snapshot_id)
        total_files = len(snap.files) if snap is not None else 0
        rows = self._read_rows(table, files, columns, decision.masked, role)
        scanned_gib = sum(f.size_bytes for f in files) / (1024 ** 3)
        return ScanResult(
            allowed=True,
            reason=decision.reason,
            masked=decision.masked,
            files_scanned=len(files),
            files_pruned=total_files - len(files),
            rows_returned=len(rows),
            data_scanned_gib=round(scanned_gib, 6),
            cost_usd=round(scanned_gib * COST_PER_GIB[engine], 6),
            rows=rows,
        )

    @staticmethod
    def _as_catalog(table: LakehouseTable):
        from .catalog import Catalog
        catalog = Catalog()
        catalog.register(table.as_dataset())
        return catalog

    @staticmethod
    def _read_rows(table: LakehouseTable, files: List[DataFile],
                   columns: List[str], masked: bool, role: str) -> List[Dict[str, object]]:
        rows: List[Dict[str, object]] = []
        for f in files:
            for i in range(f.row_count):
                row: Dict[str, object] = {}
                for col_name in columns:
                    col = table.column(col_name)
                    value: object = f"{col_name}_r{i}"
                    if masked and col.sensitivity in (CONFIDENTIAL, RESTRICTED):
                        value = mask_value(value, col.sensitivity, role)
                    row[col_name] = value
                rows.append(row)
        return rows


@dataclass
class QueryCost:
    engine: str
    table: str
    data_scanned_gib: float
    cost_usd: float


class CostTracker:
    """Per-engine compute-cost accounting for governed scans."""

    def __init__(self) -> None:
        self.queries: List[QueryCost] = []

    def record(self, engine: str, table: str, data_scanned_gib: float) -> QueryCost:
        cost = QueryCost(engine, table, round(data_scanned_gib, 6),
                         round(data_scanned_gib * COST_PER_GIB[engine], 6))
        self.queries.append(cost)
        return cost

    def total_cost(self) -> float:
        return round(sum(q.cost_usd for q in self.queries), 6)

    def total_scanned_gib(self) -> float:
        return round(sum(q.data_scanned_gib for q in self.queries), 6)

    def cost_by_table(self) -> Dict[str, float]:
        totals: Dict[str, float] = {}
        for q in self.queries:
            totals[q.table] = round(totals.get(q.table, 0.0) + q.cost_usd, 6)
        return dict(sorted(totals.items(), key=lambda kv: -kv[1]))

    def cost_by_engine(self) -> Dict[str, float]:
        totals: Dict[str, float] = {}
        for q in self.queries:
            totals[q.engine] = round(totals.get(q.engine, 0.0) + q.cost_usd, 6)
        return dict(sorted(totals.items(), key=lambda kv: -kv[1]))


def compaction_recommendation(table: LakehouseTable) -> Optional[str]:
    """Flag tables whose current snapshot is many small files.

    Returns a recommendation string, or None when the layout is healthy.
    """
    snap = table.current_snapshot
    if snap is None or not snap.files:
        return None
    avg_bytes = sum(f.size_bytes for f in snap.files) / len(snap.files)
    if len(snap.files) >= MAX_FILES_BEFORE_COMPACTION and avg_bytes < SMALL_FILE_BYTES:
        return (
            f"compact {table.name!r}: {len(snap.files)} files averaging "
            f"{avg_bytes / (1024 * 1024):.1f} MiB — rewrite into fewer, larger files"
        )
    return None


def compact(table: LakehouseTable, target_file_bytes: int = 128 * 1024 * 1024) -> Snapshot:
    """Rewrite the current snapshot's files into fewer, larger files.

    Simulated at the metadata level: rows are preserved, file count drops,
    and the rewrite is recorded as a new snapshot so lineage is kept.
    """
    snap = table.current_snapshot
    if snap is None:
        raise ValueError(f"table {table.name!r} has no snapshot to compact")
    total_rows = sum(f.row_count for f in snap.files)
    total_bytes = sum(f.size_bytes for f in snap.files)
    n_files = max(1, -(-total_bytes // target_file_bytes))  # ceil division
    merged: List[DataFile] = []
    rows_each, rem = divmod(total_rows, n_files)
    for i in range(n_files):
        rows = rows_each + (1 if i < rem else 0)
        merged.append(DataFile(
            path=f"s3://lakehouse/{table.name}/compacted/part-{i:04d}.parquet",
            partition={},
            row_count=rows,
            size_bytes=total_bytes // n_files,
            snapshot_id=0,
        ))
    return table.commit_snapshot(
        engine="spark", files=merged, rows_added=0, rows_deleted=0,
        note=f"compaction: {len(snap.files)} files -> {len(merged)} files",
    )
