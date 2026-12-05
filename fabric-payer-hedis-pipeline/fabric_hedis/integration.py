"""Integration framework and migration validation.

Commercial data arrives from many sources (SFTP drops, vendor APIs,
Azure SQL staging tables), so the platform needs one registry of
sources, one set of transform rules, and one way to prove a migration
landed correctly: source and target row counts must match, and a
checksum over the key columns must agree. A migration that fails
either check is reported, never silently accepted.

The Azure SQL staging DDL is production T-SQL for the same staging
tables this project builds locally in SQLite; it is validated
structurally by the tests, not executed against Azure SQL.
"""

import hashlib
import json


class SourceRegistry:
    """Named sources: kind is sftp | api | azure_sql | fabric."""

    def __init__(self):
        self.sources = {}

    def register(self, name, kind, config):
        if kind not in ("sftp", "api", "azure_sql", "fabric"):
            raise ValueError("unknown source kind %r" % kind)
        if name in self.sources:
            raise ValueError("source %r is already registered" % name)
        self.sources[name] = {"kind": kind, "config": dict(config)}

    def get(self, name):
        return self.sources[name]

    def sources_of_kind(self, kind):
        return sorted(n for n, s in self.sources.items()
                      if s["kind"] == kind)


def apply_transforms(row, rules):
    """Apply a list of transform rules to one row dict.

    Each rule is (column, action, arg): rename -> new name, cast ->
    int/float/str, default -> value used when the column is missing
    or None, drop -> column removed. Returns a new dict.
    """
    out = dict(row)
    for column, action, arg in rules:
        if action == "rename":
            if column in out:
                out[arg] = out.pop(column)
        elif action == "cast":
            if column in out and out[column] is not None:
                out[column] = {"int": int, "float": float,
                               "str": str}[arg](out[column])
        elif action == "default":
            if out.get(column) is None:
                out[column] = arg
        elif action == "drop":
            out.pop(column, None)
        else:
            raise ValueError("unknown transform action %r" % action)
    return out


def _checksum(rows, key_columns):
    """Stable SHA-256 over the key columns of sorted rows."""
    digest = hashlib.sha256()
    for row in sorted(rows, key=lambda r: tuple(str(r.get(c, ""))
                                                for c in key_columns)):
        payload = json.dumps([row.get(c) for c in key_columns],
                             sort_keys=True, default=str)
        digest.update(payload.encode("utf-8"))
    return digest.hexdigest()


def validate_migration(source_rows, target_rows, key_columns):
    """Prove a migration landed: row counts and key-column checksums
    must agree. Returns (ok, report dict)."""
    source_sum = _checksum(source_rows, key_columns)
    target_sum = _checksum(target_rows, key_columns)
    report = {
        "source_rows": len(source_rows),
        "target_rows": len(target_rows),
        "source_checksum": source_sum,
        "target_checksum": target_sum,
        "counts_match": len(source_rows) == len(target_rows),
        "checksums_match": source_sum == target_sum,
    }
    report["ok"] = report["counts_match"] and report["checksums_match"]
    if not report["counts_match"]:
        report["problem"] = ("row count mismatch: source %d, target %d"
                             % (len(source_rows), len(target_rows)))
    elif not report["checksums_match"]:
        report["problem"] = "checksum mismatch over %s" % (key_columns,)
    return report["ok"], report


def azure_sql_staging_ddl(table, columns):
    """T-SQL CREATE TABLE for an Azure SQL staging table.

    ``columns`` is a list of (name, sql_type) pairs. The DDL is a
    string for review and structural tests; it is not executed here.
    """
    lines = ["CREATE TABLE dbo.%s (" % table]
    defs = ["    [%s] %s NOT NULL" % (name, sql_type)
            for name, sql_type in columns]
    defs.append("    [load_id] UNIQUEIDENTIFIER NOT NULL")
    defs.append("    [loaded_at] DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME()")
    lines.append(",\n".join(defs))
    lines.append(");")
    return "\n".join(lines)
