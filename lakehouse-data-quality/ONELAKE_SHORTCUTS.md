# OneLake shortcuts, mirroring and catalog federation

Added Nov 30, 2026 for the Microsoft Software Engineer II, OneLake role
(Req 200068491). The posting's core problem is connecting AI to data
across clouds without copying it — shortcuts, mirroring, catalog
federation, Delta Lake / Apache Iceberg interop, caching, metadata sync
and one consistent security model. This module models all of it in the
same local, standard-library-only style as the rest of the project.

## What it does

- **Shortcuts** (`register_shortcut`) — a pointer to data in Azure, AWS,
  GCP, Databricks or on-premises. The record stores the external path
  and the OneLake table it shows up as, and `copied` is always `False`:
  a shortcut never copies data.
- **Mirroring** (`mirror_table`) — a simulated replicate of a source
  table: row count plus a checksum, so a later run can tell whether the
  source changed. Mirroring copies; shortcuts do not — the two are kept
  separate on purpose.
- **Catalog federation** (`federate_table`, `sync_metadata`) — map an
  external catalog table to a OneLake table, then compare the external
  schema against the federated entry. The drift report lists added and
  removed columns and the version gap; the local entry is never mutated
  by the check, so a drift is a decision, not a silent overwrite.
- **Format interop** (`convert_table_format`) — Delta Lake <-> Apache
  Iceberg descriptor conversion: shared fields (schema, partitions,
  location) carry over, and the version pointer maps to the snapshot id
  and back. Converting from plain Parquet is rejected — it has no table
  metadata to map.
- **Metadata cache** (`MetadataCache`) — a TTL cache for federated
  metadata, so stale entries expire and force a re-sync instead of
  being trusted.
- **Security** (`check_access`, `authorize_shortcut`) — a small ACL,
  default-deny: a principal may read a shortcut's table only when the
  grant lists it.

## Run

```bash
python -m pytest tests/test_shortcuts.py -q   # 20 passed
```

## Honest limits

Standard library only; no cloud API is called and no real bucket,
catalog or lake is touched. Sources are dicts supplied by the caller,
mirroring is a simulated copy with a checksum, and the catalog is an
in-memory registry. The resume does NOT claim production OneLake,
Azure, Delta Lake or Iceberg experience — that depth is project-level,
and the gaps stay flagged in the application package's NOTES.md.
