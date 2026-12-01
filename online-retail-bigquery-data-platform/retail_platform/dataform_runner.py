"""Dataform-style SQLX runner.

Each model is a .sqlx file: a JSON config block (type, tags, assertions)
followed by a SELECT. The runner executes the SELECT into a table of the
same name as the file, runs the declared assertions, and records the run
— the same contract Dataform gives on BigQuery, executed here against
the local warehouse so the models are real and testable.
"""
import json
import re
import sqlite3
from pathlib import Path

CONFIG_RE = re.compile(r"config\s*(\{.*?\})\s*(SELECT.*)", re.S | re.I)


def parse_sqlx(text):
    m = CONFIG_RE.match(text.strip())
    if not m:
        raise ValueError("sqlx file must start with a config {...} block")
    return json.loads(m.group(1)), m.group(2).strip().rstrip(";")


def run_model(conn, sqlx_path):
    """Execute one model. Returns {table, rows, assertions: [...]}."""
    config, sql = parse_sqlx(Path(sqlx_path).read_text())
    table = Path(sqlx_path).stem
    conn.execute(f"DROP TABLE IF EXISTS {table}")
    conn.execute(f"CREATE TABLE {table} AS {sql}")
    rows = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    results = []
    for kind, cols in config.get("assertions", {}).items():
        for col in cols:
            if kind == "uniqueKey":
                got = conn.execute(
                    f"SELECT COUNT(*) - COUNT(DISTINCT {col}) FROM {table}"
                ).fetchone()[0]
            elif kind == "nonNull":
                got = conn.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE {col} IS NULL").fetchone()[0]
            else:
                raise ValueError(f"unknown assertion {kind}")
            results.append({"assertion": kind, "column": col,
                            "status": "PASS" if got == 0 else "FAIL",
                            "violations": got})
    conn.execute("""CREATE TABLE IF NOT EXISTS dataform_runs
                    (model TEXT, rows INTEGER, ran_at TEXT)""")
    conn.execute("INSERT INTO dataform_runs VALUES (?, ?, datetime('now'))",
                 (table, rows))
    conn.commit()
    return {"table": table, "rows": rows, "assertions": results,
            "tags": config.get("tags", [])}


def run_all(conn, models_dir):
    """Run every .sqlx model in filename order. Returns a list of results."""
    return [run_model(conn, p)
            for p in sorted(Path(models_dir).glob("*.sqlx"))]
