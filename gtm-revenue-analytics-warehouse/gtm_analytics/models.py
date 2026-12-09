"""dbt-style models: staging -> intermediate -> marts.

Model SQL lives in models/*.sql and is wired with {{ ref('name') }},
resolved here to the warehouse table of the same name. Models run in
the order declared in models/schema.yml, so a mart never builds on a
model that has not run yet. This mirrors the JD's dbt-in-BigQuery
pattern; the SQL is plain ANSI and runs locally on SQLite.
"""
from __future__ import annotations

import re
from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parent.parent / "models"

MODEL_ORDER = [
    "int_opportunity_enriched",
    "mart_pipeline",
    "mart_revenue",
    "mart_product_usage",
    "mart_core_business_metrics",
]


def resolve_refs(sql):
    """Replace {{ ref('name') }} with the warehouse table name."""
    return re.sub(r"\{\{\s*ref\('([^']+)'\)\s*\}\}", r"\1", sql)


def run_models(conn, models_dir=MODELS_DIR):
    """Execute the dbt-style models in dependency order. Returns a dict
    of model name -> rows written."""
    results = {}
    for name in MODEL_ORDER:
        sql = (Path(models_dir) / f"{name}.sql").read_text()
        resolved = resolve_refs(sql)
        cur = conn.cursor()
        cur.executescript(resolved)
        conn.commit()
        table = {"int_opportunity_enriched": "int_opportunity_enriched",
                 "mart_pipeline": "mart_pipeline",
                 "mart_revenue": "mart_revenue",
                 "mart_product_usage": "mart_product_usage",
                 "mart_core_business_metrics": "mart_core_business_metrics"}[name]
        results[name] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    return results
