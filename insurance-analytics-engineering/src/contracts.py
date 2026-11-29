"""Source contracts: load seeded sources and validate them.

A contract names a source table, its columns, which columns hold PII,
and its freshness SLA (warn when the newest data is older than N days).
Validation never raises on bad data: every violation is a result row.
"""

import sqlite3
from datetime import date

from . import seed as seed_mod
from .yaml_lite import load as load_yaml


def load_schema(project_root):
    return load_yaml(str(project_root / "models" / "schema.yml"))


def source_tables(schema):
    """Map source table name -> contract dict from schema.yml."""
    out = {}
    for source in schema.get("sources", []):
        for table in source.get("tables", []):
            out[table["name"]] = table
    return out


def create_sources(conn, data):
    """Load seeded source data into src_* tables (raw layer)."""
    for key, table in seed_mod.SOURCE_TABLES.items():
        rows = data[key]
        cols = list(rows[0].keys())
        conn.execute(f"DROP TABLE IF EXISTS {table}")
        coldefs = ", ".join(f'"{c}" TEXT' for c in cols)
        conn.execute(f'CREATE TABLE {table} ({coldefs})')
        placeholders = ", ".join("?" for _ in cols)
        conn.executemany(
            f'INSERT INTO {table} VALUES ({placeholders})',
            [tuple(str(r[c]) if r[c] is not None else None for c in cols)
             for r in rows],
        )
    conn.commit()


def _table_columns(conn, table):
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return [r[1] for r in rows]


def validate_sources(conn, schema, run_date):
    """Check each source contract: schema, completeness, freshness.

    Returns a list of dicts: {source, check, status, detail}.
    Freshness uses the newest ingested_at (or newest date column) vs
    the run date; the SLA comes from the contract.
    """
    results = []
    for name, contract in source_tables(schema).items():
        table = seed_mod.SOURCE_TABLES[name]
        declared = [c["name"] for c in contract.get("columns", [])]
        actual = _table_columns(conn, table)
        missing = [c for c in declared if c not in actual]
        extra = [c for c in actual if c not in declared]
        results.append({
            "source": name, "check": "schema",
            "status": "PASS" if not missing and not extra else "FAIL",
            "detail": f"missing={missing} extra={extra}" if missing or extra
                      else f"{len(declared)} columns as contracted",
        })
        total = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for col in contract.get("columns", []):
            if "not_null" in (col.get("tests") or []):
                nulls = conn.execute(
                    f'SELECT COUNT(*) FROM {table} WHERE "{col["name"]}" IS NULL'
                ).fetchone()[0]
                results.append({
                    "source": name, "check": f"completeness:{col['name']}",
                    "status": "PASS" if nulls == 0 else "FAIL",
                    "detail": f"{nulls} nulls of {total} rows",
                })
        sla = contract.get("freshness_warn_after_days")
        if sla is not None:
            newest = None
            for col in ("ingested_at", "due_date", "filed_date", "issue_date"):
                if col in actual:
                    val = conn.execute(
                        f'SELECT MAX("{col}") FROM {table}').fetchone()[0]
                    if val:
                        newest = max(newest or "", str(val)[:10])
            if newest:
                lag = (run_date - date.fromisoformat(newest)).days
                results.append({
                    "source": name, "check": "freshness",
                    "status": "PASS" if lag <= sla else "FAIL",
                    "detail": f"newest={newest} lag={lag}d SLA={sla}d",
                })
    return results


def pii_columns(schema):
    """Return {source_table: [pii column, ...]} from the contracts."""
    out = {}
    for name, contract in source_tables(schema).items():
        tagged = [c["name"] for c in contract.get("columns", [])
                  if c.get("pii")]
        if tagged:
            out[name] = tagged
    return out
