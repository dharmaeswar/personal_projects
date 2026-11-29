"""Semantic layer (MetricFlow-style): governed metric definitions.

Each metric names the mart it is defined on and a SQL expression over
that mart. The build validates that the model and every referenced
column exist, then evaluates the metric against the mart that actually
ran — a metric must return exactly one non-null value. Downstream
consumers (BI, AI) read the metric, never raw mart SQL, so business
logic has one authoritative definition.
"""

import re

from .yaml_lite import load as load_yaml

IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def load_metrics(project_root):
    data = load_yaml(str(project_root / "configs" / "semantic_layer.yaml"))
    return data.get("metrics", [])


def validate_metrics(conn, metrics):
    results = []
    for metric in metrics:
        model = metric["model"]
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({model})")] \
            if _table_exists(conn, model) else []
        missing_cols = [c for c in IDENT.findall(metric["expression"])
                        if c not in cols and c.upper() not in
                        ("SUM", "AVG", "COUNT", "MIN", "MAX", "CAST",
                         "COALESCE", "NULL")]
        if not _table_exists(conn, model):
            results.append({"metric": metric["name"], "status": "FAIL",
                            "value": None,
                            "detail": f"model {model} does not exist"})
            continue
        if missing_cols:
            results.append({"metric": metric["name"], "status": "FAIL",
                            "value": None,
                            "detail": f"unknown columns: {missing_cols}"})
            continue
        row = conn.execute(
            f"SELECT {metric['expression']} AS value FROM {model}"
        ).fetchone()
        value = row[0] if row else None
        results.append({
            "metric": metric["name"], "status":
                "PASS" if value is not None else "FAIL",
            "value": value,
            "detail": f"defined on {model}; value={value}",
        })
    return results


def _table_exists(conn, table):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,)).fetchone() is not None
