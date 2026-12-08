"""CSV ingestion: parse client files, infer a schema, stage rows locally.

The local store is SQLite — the stand-in for the Snowflake target. Every
row is tagged with its source file and schema version, and malformed rows
are reported instead of silently dropped.
"""

from __future__ import annotations

import csv
import io
import re
import sqlite3
from datetime import date

from .models import FieldType, SourceField

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_INT_RE = re.compile(r"^-?\d+$")
_NUM_RE = re.compile(r"^-?\d+(\.\d+)?$")


def infer_type(values: list[str]) -> FieldType:
    non_empty = [v for v in values if v.strip() != ""]
    if not non_empty:
        return FieldType.STRING
    if all(_DATE_RE.match(v) for v in non_empty):
        return FieldType.DATE
    if all(_INT_RE.match(v) for v in non_empty):
        return FieldType.INTEGER
    if all(_NUM_RE.match(v) for v in non_empty):
        return FieldType.NUMBER
    if all(v.lower() in {"true", "false", "yes", "no", "y", "n"} for v in non_empty):
        return FieldType.BOOLEAN
    return FieldType.STRING


def parse_csv(text: str) -> tuple[list[SourceField], list[dict[str, str]], list[str]]:
    """Parse CSV text -> (fields, rows, errors)."""
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValueError("CSV has no header row")
    rows: list[dict[str, str]] = []
    errors: list[str] = []
    for i, raw in enumerate(reader, start=2):
        if None in raw or any(v is None for v in raw.values()):
            errors.append(f"line {i}: ragged row, skipped")
            continue
        rows.append({k.strip(): (v or "").strip() for k, v in raw.items()})
    fields = []
    for name in reader.fieldnames:
        name = name.strip()
        values = [r.get(name, "") for r in rows]
        fields.append(
            SourceField(
                name=name,
                inferred_type=infer_type(values),
                sample_values=values[:3],
                nullable=any(v == "" for v in values),
            )
        )
    return fields, rows, errors


def stage_rows(conn: sqlite3.Connection, dataset_id: str, rows: list[dict[str, str]]) -> int:
    """Stage raw rows into a local table (Snowflake stand-in)."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS staged_rows "
        "(dataset_id TEXT, row_no INTEGER, payload TEXT, source_file TEXT, schema_version TEXT)"
    )
    import json

    for i, row in enumerate(rows):
        conn.execute(
            "INSERT INTO staged_rows VALUES (?, ?, ?, ?, ?)",
            (dataset_id, i, json.dumps(row), dataset_id, "v1"),
        )
    conn.commit()
    return len(rows)


def load_dataset(conn: sqlite3.Connection, dataset_id: str) -> list[dict[str, str]]:
    import json

    cur = conn.execute(
        "SELECT payload FROM staged_rows WHERE dataset_id = ? ORDER BY row_no",
        (dataset_id,),
    )
    return [json.loads(r[0]) for r in cur.fetchall()]


def today_iso() -> str:
    return date.today().isoformat()
