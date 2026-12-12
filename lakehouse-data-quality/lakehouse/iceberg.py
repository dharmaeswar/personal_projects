"""Iceberg-style open table format patterns, modelled locally.

Added Dec 12, 2026 for a Snowflake Software Development Engineer role
(Bellevue WA, telecommuting permitted) whose JD asks for distributed
systems, data pipelines, SQL, algorithms/data structures, database
internals or data governance, and open data lakes / open table formats
such as Apache Iceberg.

This is a *model* of the Iceberg table format semantics, not Apache
Iceberg itself: no Iceberg library, catalog service (REST/Hive/Glue),
object store, or query engine is involved, and data files are JSON
lines standing in for Parquet. What is modelled faithfully, because it
is the part a table-format engineer reasons about:

- **Table metadata** (``metadata.json``): format-version, table UUID,
  schemas with stable field IDs, partition specs, snapshot log,
  current-snapshot-id, and a ``main`` ref -- the same shape an Iceberg
  catalog persists, swapped atomically on every commit.
- **Schema evolution by field ID**: adding a column allocates a new
  field ID and a new schema-id without rewriting history; renaming a
  column keeps its field ID, so old data files stay readable.
- **Hidden partitioning**: rows are grouped by partition-spec values
  (identity, or ``day`` of a timestamp) derived at write time; readers
  never filter on a partition column by hand.
- **Manifests with column bounds**: every data file records its
  partition values plus per-column lower/upper bounds, so scan
  planning prunes files by partition first, then by bounds, before
  opening anything.
- **Snapshots and time travel**: append / overwrite / delete commits
  each create an immutable snapshot with a parent pointer; a scan can
  pin any retained snapshot id.
- **Optimistic concurrency**: a commit may declare the snapshot it was
  based on; if another writer moved ``main`` first, the commit fails
  with :class:`CommitConflict` instead of silently overwriting.
- **Governance**: snapshot expiry by retention count, orphan-file
  detection (files only referenced by expired snapshots), rollback to
  an ancestor snapshot, and a small catalog registry carrying owner
  and retention metadata per table.

All data is synthetic and seeded by the caller. Nothing here claims
production Apache Iceberg, Snowflake, or open-lakehouse experience.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field as dc_field
from pathlib import Path

FORMAT_VERSION = 2
METADATA_FILE = "metadata.json"

_TYPES = {"int": int, "long": int, "double": (int, float),
          "string": str, "boolean": bool}


class CommitConflict(RuntimeError):
    """Another writer committed first; rebase and retry."""


class SchemaError(ValueError):
    """A row or schema change violates the table schema."""


@dataclass(frozen=True)
class Field:
    id: int
    name: str
    type: str
    required: bool = False

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "type": self.type,
                "required": self.required}


@dataclass
class Schema:
    schema_id: int
    fields: list[Field]

    def field(self, name: str) -> Field:
        for f in self.fields:
            if f.name == name:
                return f
        raise SchemaError(f"unknown field: {name}")

    def to_dict(self) -> dict:
        return {"schema-id": self.schema_id, "type": "struct",
                "fields": [f.to_dict() for f in self.fields]}

    @staticmethod
    def from_dict(d: dict) -> "Schema":
        return Schema(d["schema-id"],
                      [Field(**f) for f in d["fields"]])


@dataclass(frozen=True)
class PartitionField:
    source: str          # column name
    transform: str = "identity"   # identity | day

    def value(self, row: dict):
        v = row.get(self.source)
        if v is None:
            return None
        if self.transform == "day":
            return str(v)[:10]          # YYYY-MM-DD of a timestamp
        if self.transform == "identity":
            return v
        raise SchemaError(f"unsupported transform: {self.transform}")

    def name(self) -> str:
        return self.source if self.transform == "identity" \
            else f"{self.source}_{self.transform}"


def _check_value(f: Field, v) -> None:
    if v is None:
        if f.required:
            raise SchemaError(f"required field {f.name} is null")
        return
    if f.type == "boolean" and not isinstance(v, bool):
        raise SchemaError(f"{f.name}: expected boolean, got {v!r}")
    if f.type in ("int", "long") and isinstance(v, bool):
        raise SchemaError(f"{f.name}: expected {f.type}, got {v!r}")
    if not isinstance(v, _TYPES[f.type]):
        raise SchemaError(f"{f.name}: expected {f.type}, got {v!r}")


@dataclass
class DataFile:
    path: str
    partition: dict
    record_count: int
    bounds: dict = dc_field(default_factory=dict)  # name -> [lo, hi]

    def to_dict(self) -> dict:
        return {"file-path": self.path, "partition": self.partition,
                "record-count": self.record_count,
                "column-bounds": self.bounds}

    @staticmethod
    def from_dict(d: dict) -> "DataFile":
        return DataFile(d["file-path"], d["partition"],
                        d["record-count"], d["column-bounds"])


@dataclass
class ScanPlan:
    snapshot_id: int | None
    files: list[DataFile]
    files_pruned_by_partition: int
    files_pruned_by_bounds: int

    @property
    def files_scanned(self) -> int:
        return len(self.files)


class IcebergTable:
    """A versioned open-format table: metadata + manifests + data files."""

    def __init__(self, table_dir: str | Path, name: str,
                 schema: Schema,
                 partition_fields: list[PartitionField] | None = None,
                 owner: str = "data-platform", retention_days: int = 90):
        self.dir = Path(table_dir)
        self.name = name
        (self.dir / "data").mkdir(parents=True, exist_ok=True)
        (self.dir / "metadata").mkdir(parents=True, exist_ok=True)
        meta_path = self.dir / "metadata" / METADATA_FILE
        if meta_path.exists():
            self._meta = json.loads(meta_path.read_text())
        else:
            self._meta = {
                "format-version": FORMAT_VERSION,
                "table-uuid": str(uuid.uuid4()),
                "location": str(self.dir),
                "last-sequence-number": 0,
                "last-column-id": max(f.id for f in schema.fields),
                "schemas": [schema.to_dict()],
                "current-schema-id": schema.schema_id,
                "partition-specs": [{
                    "spec-id": 0,
                    "fields": [{"source": p.source,
                                "transform": p.transform,
                                "name": p.name()}
                               for p in (partition_fields or [])]}],
                "default-spec-id": 0,
                "snapshots": [],
                "current-snapshot-id": None,
                "refs": {"main": {"snapshot-id": None, "type": "branch"}},
                "properties": {"owner": owner,
                               "retention-days": retention_days},
            }
            self._save()

    # -- metadata ------------------------------------------------------
    def _save(self) -> None:
        """Atomic metadata swap: write temp, then rename over."""
        p = self.dir / "metadata" / METADATA_FILE
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self._meta, indent=2, sort_keys=True))
        tmp.replace(p)

    @property
    def metadata(self) -> dict:
        return json.loads(json.dumps(self._meta))

    @property
    def schema(self) -> Schema:
        sid = self._meta["current-schema-id"]
        return Schema.from_dict(
            next(s for s in self._meta["schemas"]
                 if s["schema-id"] == sid))

    @property
    def current_snapshot_id(self) -> int | None:
        return self._meta["current-snapshot-id"]

    def snapshots(self) -> list[dict]:
        return list(self._meta["snapshots"])

    def _partition_fields(self) -> list[PartitionField]:
        spec = self._meta["partition-specs"][self._meta["default-spec-id"]]
        return [PartitionField(f["source"], f["transform"])
                for f in spec["fields"]]

    # -- schema evolution ----------------------------------------------
    def add_column(self, name: str, type_: str,
                   required: bool = False) -> Schema:
        """New field ID + new schema-id; history is not rewritten."""
        cur = self.schema
        if any(f.name == name for f in cur.fields):
            raise SchemaError(f"column already exists: {name}")
        new_id = self._meta["last-column-id"] + 1
        self._meta["last-column-id"] = new_id
        new_schema = Schema(cur.schema_id + 1,
                            cur.fields + [Field(new_id, name, type_,
                                                required)])
        self._meta["schemas"].append(new_schema.to_dict())
        self._meta["current-schema-id"] = new_schema.schema_id
        self._save()
        return new_schema

    def rename_column(self, old: str, new: str) -> Schema:
        """Rename keeps the field ID, so old files stay readable."""
        cur = self.schema
        target = cur.field(old)
        fields = [Field(f.id, new if f.id == target.id else f.name,
                        f.type, f.required) for f in cur.fields]
        new_schema = Schema(cur.schema_id + 1, fields)
        self._meta["schemas"].append(new_schema.to_dict())
        self._meta["current-schema-id"] = new_schema.schema_id
        self._save()
        return new_schema

    # -- writes ----------------------------------------------------------
    def _validate(self, rows: list[dict]) -> None:
        schema = self.schema
        known = {f.name for f in schema.fields}
        for row in rows:
            unknown = set(row) - known
            if unknown:
                raise SchemaError(f"unknown columns: {sorted(unknown)}")
            for f in schema.fields:
                _check_value(f, row.get(f.name))

    def _write_files(self, rows: list[dict]) -> list[DataFile]:
        pfields = self._partition_fields()
        groups: dict[tuple, list[dict]] = {}
        for row in rows:
            key = tuple(p.value(row) for p in pfields)
            groups.setdefault(key, []).append(row)
        files = []
        for key, group in sorted(groups.items(), key=lambda kv: str(kv[0])):
            partition = {p.name(): v for p, v in zip(pfields, key)}
            rel = "data/" + "/".join(
                f"{k}={v}" for k, v in partition.items()) \
                if partition else "data"
            fname = f"{rel}/data-{uuid.uuid4().hex[:12]}.jsonl"
            path = self.dir / fname
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("".join(json.dumps(r, sort_keys=True) + "\n"
                                    for r in group))
            bounds = {}
            for f in self.schema.fields:
                vals = [r[f.name] for r in group if r.get(f.name) is not None]
                if vals and f.type in ("int", "long", "double", "string"):
                    bounds[f.name] = [min(vals), max(vals)]
            files.append(DataFile(fname, partition, len(group), bounds))
        return files

    def _commit(self, operation: str, added: list[DataFile],
                removed: list[DataFile],
                expected_snapshot_id: int | None) -> int:
        if expected_snapshot_id is not None and \
                expected_snapshot_id != self.current_snapshot_id:
            raise CommitConflict(
                f"based on snapshot {expected_snapshot_id}, but main is "
                f"at {self.current_snapshot_id}; rebase and retry")
        seq = self._meta["last-sequence-number"] + 1
        self._meta["last-sequence-number"] = seq
        snap_id = seq * 1000 + len(self._meta["snapshots"]) + 1
        manifest = ([{"status": "added", "data-file": f.to_dict()}
                     for f in added] +
                    [{"status": "deleted", "data-file": f.to_dict()}
                     for f in removed])
        mpath = self.dir / "metadata" / f"manifest-{snap_id}.json"
        mpath.write_text(json.dumps(manifest, indent=2, sort_keys=True))
        parent_files = self._live_files(self.current_snapshot_id)
        live = [f for f in parent_files
                if f.path not in {r.path for r in removed}] + added
        self._meta["snapshots"].append({
            "snapshot-id": snap_id,
            "parent-snapshot-id": self.current_snapshot_id,
            "sequence-number": seq,
            "timestamp-ms": int(time.time() * 1000),
            "operation": operation,
            "manifest": f"metadata/manifest-{snap_id}.json",
            "summary": {"added-records": sum(f.record_count for f in added),
                        "deleted-records":
                            sum(f.record_count for f in removed),
                        "total-records": sum(f.record_count for f in live),
                        "total-data-files": len(live)},
            "live-files": [f.to_dict() for f in live],
        })
        self._meta["current-snapshot-id"] = snap_id
        self._meta["refs"]["main"]["snapshot-id"] = snap_id
        self._save()
        return snap_id

    def append(self, rows: list[dict],
               expected_snapshot_id: int | None = None) -> int:
        if not rows:
            raise SchemaError("append of zero rows")
        self._validate(rows)
        return self._commit("append", self._write_files(rows), [],
                            expected_snapshot_id)

    def overwrite_partition(self, partition: dict, rows: list[dict],
                            expected_snapshot_id: int | None = None) -> int:
        """Replace one partition's files (dynamic partition overwrite)."""
        self._validate(rows)
        removed = [f for f in self._live_files(self.current_snapshot_id)
                   if all(f.partition.get(k) == v
                          for k, v in partition.items())]
        return self._commit("overwrite", self._write_files(rows), removed,
                            expected_snapshot_id)

    def delete_where(self, field: str, value,
                     expected_snapshot_id: int | None = None) -> int:
        """Row-level delete as copy-on-write over affected files."""
        kept_files, removed, kept_rows = [], [], []
        for f in self._live_files(self.current_snapshot_id):
            rows = self._read_file(f)
            survivors = [r for r in rows if r.get(field) != value]
            if len(survivors) == len(rows):
                kept_files.append(f)
            else:
                removed.append(f)
                kept_rows.extend(survivors)
        added = self._write_files(kept_rows) if kept_rows else []
        return self._commit("delete", added, removed, expected_snapshot_id)

    # -- reads -----------------------------------------------------------
    def _live_files(self, snapshot_id: int | None) -> list[DataFile]:
        if snapshot_id is None:
            return []
        snap = next((s for s in self._meta["snapshots"]
                     if s["snapshot-id"] == snapshot_id), None)
        if snap is None:
            raise KeyError(f"unknown or expired snapshot: {snapshot_id}")
        return [DataFile.from_dict(d) for d in snap["live-files"]]

    def _read_file(self, f: DataFile) -> list[dict]:
        return [json.loads(line)
                for line in (self.dir / f.path).read_text().splitlines()
                if line.strip()]

    def plan_scan(self, predicate: dict | None = None,
                  snapshot_id: int | None = None) -> ScanPlan:
        """Prune by partition values, then by per-file column bounds.

        ``predicate`` maps column -> (op, value), op in eq/gt/ge/lt/le.
        """
        snap = self.current_snapshot_id if snapshot_id is None \
            else snapshot_id
        files = self._live_files(snap)
        predicate = predicate or {}
        pnames = {p.name(): p for p in self._partition_fields()}
        kept, pruned_p, pruned_b = [], 0, 0
        for f in files:
            drop = False
            for col, (op, val) in predicate.items():
                if col in pnames and op == "eq" and \
                        f.partition.get(col) != val:
                    drop = True
                    pruned_p += 1
                    break
            if drop:
                continue
            for col, (op, val) in predicate.items():
                if col in f.bounds:
                    lo, hi = f.bounds[col]
                    if (op == "eq" and not lo <= val <= hi) or \
                       (op == "gt" and hi <= val) or \
                       (op == "ge" and hi < val) or \
                       (op == "lt" and lo >= val) or \
                       (op == "le" and lo > val):
                        drop = True
                        pruned_b += 1
                        break
            if not drop:
                kept.append(f)
        return ScanPlan(snap, kept, pruned_p, pruned_b)

    def scan(self, predicate: dict | None = None,
             snapshot_id: int | None = None) -> list[dict]:
        plan = self.plan_scan(predicate, snapshot_id)
        rows = [r for f in plan.files for r in self._read_file(f)]
        for col, (op, val) in (predicate or {}).items():
            rows = [r for r in rows if r.get(col) is not None and
                    {"eq": r[col] == val, "gt": r[col] > val,
                     "ge": r[col] >= val, "lt": r[col] < val,
                     "le": r[col] <= val}[op]]
        return rows

    # -- governance --------------------------------------------------------
    def expire_snapshots(self, retain_last: int) -> dict:
        """Expire all but the newest ``retain_last`` snapshots (never the
        current one); report files orphaned by the expiry."""
        snaps = self._meta["snapshots"]
        if retain_last < 1:
            raise ValueError("retain_last must be >= 1")
        keep = snaps[-retain_last:]
        expired = snaps[:-retain_last] if len(snaps) > retain_last else []
        live_paths = {d["file-path"] for s in keep
                      for d in s["live-files"]}
        orphans = sorted({d["file-path"] for s in expired
                          for d in s["live-files"]} - live_paths)
        self._meta["snapshots"] = keep
        self._save()
        return {"expired-snapshots": [s["snapshot-id"] for s in expired],
                "orphan-files": orphans}

    def rollback(self, snapshot_id: int) -> int:
        """Move ``main`` back to a retained ancestor snapshot."""
        ids = [s["snapshot-id"] for s in self._meta["snapshots"]]
        if snapshot_id not in ids:
            raise KeyError(f"unknown or expired snapshot: {snapshot_id}")
        self._meta["current-snapshot-id"] = snapshot_id
        self._meta["refs"]["main"]["snapshot-id"] = snapshot_id
        self._save()
        return snapshot_id


class Catalog:
    """Minimal catalog registry: name -> table location + governance."""

    def __init__(self):
        self._tables: dict[str, IcebergTable] = {}

    def register(self, table: IcebergTable) -> None:
        if table.name in self._tables:
            raise KeyError(f"table already registered: {table.name}")
        self._tables[table.name] = table

    def load(self, name: str) -> IcebergTable:
        return self._tables[name]

    def list_tables(self) -> list[dict]:
        out = []
        for name, t in sorted(self._tables.items()):
            meta = t.metadata
            out.append({"name": name, "location": meta["location"],
                        "owner": meta["properties"]["owner"],
                        "retention-days":
                            meta["properties"]["retention-days"],
                        "current-snapshot-id": t.current_snapshot_id,
                        "snapshots": len(t.snapshots())})
        return out
