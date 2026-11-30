"""Multi-cloud shortcuts, mirroring and catalog federation for OneLake.

OneLake brings data together *without copying it*: a shortcut is a pointer
to data that lives in another cloud (Azure Data Lake Storage, Amazon S3,
Google Cloud Storage, Databricks, or an on-premises system), mirroring
replicates a source table into OneLake on a schedule, and catalog
federation maps external catalog tables to OneLake tables with metadata
kept in sync. This module models those three mechanisms plus the two
supporting concerns from the OneLake posting — open-table-format
interoperability (Delta Lake <-> Apache Iceberg) and one consistent
security model (a small ACL checked before any shortcut is read).

This runs locally with the Python standard library only. No cloud API is
called, no real bucket or catalog is read, and no data is copied to a
real lake: sources are plain dicts supplied by the caller, mirroring is a
simulated copy with a checksum so drift is detectable, and the "catalog"
is an in-memory registry. The code models the concepts; it does not claim
a production OneLake run.
"""

from __future__ import annotations

import hashlib
import json
import time

SUPPORTED_PROVIDERS = {"azure", "aws", "gcp", "databricks", "onprem"}
SUPPORTED_FORMATS = {"delta", "iceberg", "parquet"}


class ShortcutError(ValueError):
    """Raised when a shortcut, mirror, catalog or format request is invalid."""


# --- Shortcuts -----------------------------------------------------------

def register_shortcut(registry: dict, *, name: str, provider: str,
                      source_path: str, target_table: str,
                      table_format: str = "delta",
                      owner: str = "dharmaeswar") -> dict:
    """Register a shortcut: a pointer to external data, not a copy.

    ``registry`` maps shortcut name -> shortcut record. ``source_path`` is
    the external location (e.g. ``s3://bucket/prefix``); ``target_table``
    is the OneLake table the data shows up as. Raises ShortcutError for
    an unknown provider, an unknown format, a duplicate name, or an empty
    path/table.
    """
    if provider not in SUPPORTED_PROVIDERS:
        raise ShortcutError(f"unsupported provider: {provider!r}")
    if table_format not in SUPPORTED_FORMATS:
        raise ShortcutError(f"unsupported table format: {table_format!r}")
    if not name or not source_path or not target_table:
        raise ShortcutError("name, source_path and target_table must be non-empty")
    if name in registry:
        raise ShortcutError(f"shortcut already exists: {name!r}")
    record = {
        "name": name,
        "provider": provider,
        "source_path": source_path,
        "target_table": target_table,
        "format": table_format,
        "owner": owner,
        "copied": False,  # a shortcut never copies data; it points at it
    }
    registry[name] = record
    return record


def resolve_shortcut(registry: dict, name: str) -> dict:
    """Return the shortcut record for ``name`` (KeyError if unknown)."""
    return registry[name]


# --- Mirroring -----------------------------------------------------------

def _checksum(rows: list[dict]) -> str:
    canonical = json.dumps(rows, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def mirror_table(source_rows: list[dict], previous: dict | None = None,
                 *, source_name: str = "source") -> dict:
    """Simulate mirroring a source table into OneLake.

    Returns a mirror state: row count, checksum, and whether the source
    changed since ``previous`` (``changed=True`` when there is no previous
    state or the checksum differs). Mirroring copies rows; a shortcut
    does not — the two mechanisms are deliberately separate.
    """
    checksum = _checksum(source_rows)
    changed = previous is None or previous.get("checksum") != checksum
    return {
        "source": source_name,
        "rows": len(source_rows),
        "checksum": checksum,
        "changed": changed,
        "lag_seconds": 0,  # simulated mirror runs immediately; real lag is measured, not assumed
    }


# --- Catalog federation + metadata sync ----------------------------------

def federate_table(catalog: dict, *, external_catalog: str, table: str,
                   columns: list[str], schema_version: int,
                   table_format: str = "delta") -> dict:
    """Map an external catalog table to a OneLake table.

    ``catalog`` maps OneLake table name -> federated entry. Raises
    ShortcutError for a duplicate table, an unknown format, or an empty
    column list.
    """
    if table_format not in SUPPORTED_FORMATS:
        raise ShortcutError(f"unsupported table format: {table_format!r}")
    if not columns:
        raise ShortcutError("federated table needs at least one column")
    if table in catalog:
        raise ShortcutError(f"table already federated: {table!r}")
    entry = {
        "table": table,
        "external_catalog": external_catalog,
        "columns": list(columns),
        "schema_version": schema_version,
        "format": table_format,
    }
    catalog[table] = entry
    return entry


def sync_metadata(local_entry: dict, external_columns: list[str],
                  external_version: int) -> dict:
    """Compare an external catalog table against the federated entry.

    Returns a drift report: added/removed columns, whether the schemas
    match, and the version gap. The local entry is NOT mutated here — the
    caller decides whether a drift is safe to accept.
    """
    local_cols = set(local_entry["columns"])
    external_cols = set(external_columns)
    return {
        "table": local_entry["table"],
        "in_sync": local_cols == external_cols,
        "added": sorted(external_cols - local_cols),
        "removed": sorted(local_cols - external_cols),
        "local_version": local_entry["schema_version"],
        "external_version": external_version,
        "version_gap": external_version - local_entry["schema_version"],
    }


# --- Delta Lake <-> Apache Iceberg interop --------------------------------

def convert_table_format(descriptor: dict, target_format: str) -> dict:
    """Convert a table descriptor between Delta Lake and Apache Iceberg.

    Both formats describe the same logical table (schema, partition
    columns, snapshot/version pointer, location); the conversion maps the
    format-specific fields and keeps the shared ones. ``parquet`` has no
    table-level metadata to convert from, so converting *from* parquet is
    rejected; converting *to* parquet drops the snapshot pointer.
    Raises ShortcutError for an unknown source or target format.
    """
    source_format = descriptor.get("format")
    if source_format not in SUPPORTED_FORMATS or target_format not in SUPPORTED_FORMATS:
        raise ShortcutError(f"unsupported format conversion: {source_format!r} -> {target_format!r}")
    if source_format == "parquet":
        raise ShortcutError("cannot convert from plain parquet: no table metadata to map")
    if source_format == target_format:
        return dict(descriptor)
    converted = {
        "table": descriptor["table"],
        "format": target_format,
        "schema": list(descriptor["schema"]),
        "partition_columns": list(descriptor.get("partition_columns", [])),
        "location": descriptor["location"],
    }
    if target_format == "delta":
        converted["version"] = descriptor.get("snapshot_id", descriptor.get("version", 0))
    elif target_format == "iceberg":
        converted["snapshot_id"] = descriptor.get("version", descriptor.get("snapshot_id", 0))
    else:  # target parquet: no snapshot/version pointer survives
        pass
    return converted


# --- Metadata cache ------------------------------------------------------

class MetadataCache:
    """A small TTL cache for federated catalog metadata.

    ``ttl_seconds`` bounds staleness: a lookup after the TTL returns
    None so the caller re-syncs from the external catalog instead of
    trusting old metadata. ``time_fn`` exists so tests can move time
    without sleeping.
    """

    def __init__(self, ttl_seconds: float = 300.0, time_fn=time.monotonic):
        self.ttl_seconds = ttl_seconds
        self._time = time_fn
        self._store: dict[str, tuple[float, object]] = {}

    def put(self, key: str, value: object) -> None:
        self._store[key] = (self._time(), value)

    def get(self, key: str):
        entry = self._store.get(key)
        if entry is None:
            return None
        stored_at, value = entry
        if self._time() - stored_at > self.ttl_seconds:
            del self._store[key]
            return None
        return value

    def invalidate(self, key: str) -> None:
        self._store.pop(key, None)


# --- One consistent security model ---------------------------------------

def check_access(grants: dict, *, principal: str, operation: str,
                 resource: str) -> bool:
    """Check one ACL: does ``principal`` have ``operation`` on ``resource``?

    ``grants`` maps principal -> {resource: [operations]}. Unknown
    principals and unlisted operations are denied — the default is deny.
    """
    allowed = grants.get(principal, {}).get(resource, [])
    return operation in allowed


def authorize_shortcut(grants: dict, *, principal: str,
                       shortcut: dict) -> bool:
    """A shortcut may be read only when its owner-granted ACL allows it."""
    return check_access(grants, principal=principal, operation="read",
                        resource=shortcut["target_table"])


# --- Reporting -----------------------------------------------------------

def render_shortcut_report(registry: dict) -> list[str]:
    """One line per shortcut: name, provider, source, table, format."""
    lines = [f"{len(registry)} shortcut(s) registered, no data copied:"]
    for name in sorted(registry):
        rec = registry[name]
        lines.append(
            f"- {name}: {rec['provider']} {rec['source_path']} "
            f"-> {rec['target_table']} ({rec['format']})"
        )
    return lines
