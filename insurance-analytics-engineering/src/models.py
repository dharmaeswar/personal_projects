"""dbt-style model runner: resolve refs, run layered SQL models.

Models run in dependency order (staging -> intermediate -> mart).
``{{ ref('model') }}`` resolves to the model table; ``{{ source('raw',
'table') }}`` resolves to the raw ``src_*`` table. The intermediate
model is incremental: ``{{ watermark }}`` is replaced with the newest
``premium_month`` already loaded, so a re-run inserts 0 new rows.
"""

import re
import sqlite3

from . import seed as seed_mod

MODEL_ORDER = [
    "stg_policies",
    "stg_premiums",
    "stg_claims",
    "int_policy_monthly",
    "mart_persistency",
    "mart_claims_experience",
    "mart_agent_production",
]

INCREMENTAL = {"int_policy_monthly": "premium_month"}

REF_RE = re.compile(r"\{\{\s*ref\('([^']+)'\)\s*\}\}")
SOURCE_RE = re.compile(r"\{\{\s*source\('[^']+',\s*'([^']+)'\)\s*\}\}")
WATERMARK_RE = re.compile(r"\{\{\s*watermark\s*\}\}")


def read_model_sql(project_root, name):
    path = project_root / "models" / f"{name}.sql"
    return path.read_text(encoding="utf-8")


def resolve_sql(sql, watermark="0000-00"):
    sql = REF_RE.sub(lambda m: m.group(1), sql)
    sql = SOURCE_RE.sub(lambda m: seed_mod.SOURCE_TABLES[m.group(1)], sql)
    sql = WATERMARK_RE.sub(watermark, sql)
    return sql


def find_refs(sql):
    refs = REF_RE.findall(sql)
    refs += [seed_mod.SOURCE_TABLES[s] for s in SOURCE_RE.findall(sql)]
    return refs


def get_watermark(conn, model):
    col = INCREMENTAL[model]
    if not table_exists(conn, model):
        return "0000-00"
    val = conn.execute(f"SELECT MAX({col}) FROM {model}").fetchone()[0]
    return val or "0000-00"


def table_exists(conn, table):
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,)).fetchone()
    return row is not None


def run_model(conn, project_root, name):
    """Run one model. Returns (rows_written, watermark_used)."""
    sql = resolve_sql(read_model_sql(project_root, name))
    if name in INCREMENTAL:
        watermark = get_watermark(conn, name)
        sql = resolve_sql(read_model_sql(project_root, name),
                          watermark=watermark)
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {name} ("
            f"policy_id TEXT, premium_month TEXT, premiums_due INTEGER, "
            f"premiums_paid INTEGER, amount_due REAL, amount_paid REAL, "
            f"PRIMARY KEY (policy_id, premium_month))")
        before = conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        conn.execute(
            f"INSERT OR REPLACE INTO {name} {sql}")
        after = conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        conn.commit()
        return after - before, watermark
    conn.execute(f"DROP TABLE IF EXISTS {name}")
    conn.execute(f"CREATE TABLE {name} AS {sql}")
    rows = conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
    conn.commit()
    return rows, None


def run_all(conn, project_root):
    results = {}
    for name in MODEL_ORDER:
        rows, watermark = run_model(conn, project_root, name)
        results[name] = {"rows": rows, "watermark": watermark}
    return results
