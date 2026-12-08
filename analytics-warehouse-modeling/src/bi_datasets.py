"""BI dataset preparation for Hex / Looker / Tableau.

Added Dec 8, 2026 for the Coinbase Data Analytics Engineer role
(P79048): the posting asks for supporting dashboards in Hex, Looker
or Tableau by preparing and validating the datasets behind them.
This module turns each dbt-style mart into a validated, documented
dataset descriptor a BI tool can consume: the source mart, the grain
(one row per ...), the columns, the SQL a dashboard would run, the
row count, and a freshness verdict against the SLA. A dataset is
only published when its mart exists, its grain is unique, and every
declared column is present — a broken dataset raises instead of
shipping a dashboard that silently disagrees with the warehouse.

Honest limits: these are descriptors + SQL, not live Hex/Looker/
Tableau connections; the project runs locally on SQLite as a
stand-in for Snowflake, and the SQL is plain ANSI so the same
statements run against Snowflake with the warehouse name swapped in.
"""
from __future__ import annotations

import sqlite3
from datetime import date

from src.quality import SLA_DAYS

# One entry per BI dataset: the mart it reads, its grain (the columns
# that make one row), and the BI tools it is built to feed.
BI_DATASETS = [
    {
        "name": "service_adoption_monthly",
        "source_mart": "mart_service_adoption",
        "bi_tools": ["Tableau", "Hex", "Looker"],
        "grain": ["year", "month", "service_code", "tier", "region_code"],
        "measures": ["active_days", "distinct_accounts", "total_usage",
                     "total_cost_usd"],
        "description": "Monthly service adoption by service and region — "
                       "the dataset behind 'which services drive usage "
                       "and cost, where'.",
    },
    {
        "name": "cost_by_tier",
        "source_mart": "mart_cost_by_tier",
        "bi_tools": ["Tableau", "Hex", "Looker"],
        "grain": ["tier", "account_type"],
        "measures": ["total_usage", "total_cost_usd",
                     "avg_daily_cost_usd", "pct_of_total_cost"],
        "description": "Cost and usage by pricing tier and account type, "
                       "with each row's share of total cost — the dataset "
                       "behind a cost-breakdown dashboard.",
    },
    {
        "name": "data_quality_by_run",
        "source_mart": "mart_data_quality",
        "bi_tools": ["Tableau", "Hex", "Looker"],
        "grain": ["run_date", "check_name"],
        "measures": ["passed"],
        "description": "One row per quality check per run — the dataset "
                       "behind a data-quality dashboard; a failing check "
                       "shows up as a row, never as a silent gap.",
    },
]


def _mart_columns(conn: sqlite3.Connection, mart: str) -> list[str]:
    rows = conn.execute(f"PRAGMA table_info({mart})").fetchall()
    if not rows:
        raise ValueError(f"BI dataset source mart {mart!r} does not exist")
    return [r["name"] for r in rows]


def _check_grain_unique(conn: sqlite3.Connection, mart: str,
                        grain: list[str]) -> int:
    """Raise if two rows share a grain key; return the row count."""
    keys = ", ".join(grain)
    dupes = conn.execute(
        f"SELECT COUNT(*) AS n FROM (SELECT {keys} FROM {mart} "
        f"GROUP BY {keys} HAVING COUNT(*) > 1)").fetchone()["n"]
    if dupes:
        raise ValueError(
            f"mart {mart!r} has {dupes} grain key(s) with duplicate rows")
    return conn.execute(f"SELECT COUNT(*) AS n FROM {mart}").fetchone()["n"]


def dataset_sql(spec: dict) -> str:
    """The SELECT a BI tool runs for this dataset (mart + grain order)."""
    cols = spec["grain"] + [m for m in spec["measures"]]
    order = ", ".join(spec["grain"])
    return (f"SELECT {', '.join(cols)} FROM {spec['source_mart']} "
            f"ORDER BY {order}")


def prepare_bi_datasets(conn: sqlite3.Connection, run_date: str,
                        sla_days: int = SLA_DAYS) -> list[dict]:
    """Validate every registered dataset and return its descriptor.

    Freshness is judged on the warehouse's newest usage date
    (``dim_date``), not on the run clock: a dataset is fresh when the
    newest loaded usage date is within ``sla_days`` of ``run_date``.
    A stale dataset is still returned, flagged ``fresh: False`` —
    dashboards must show the staleness, not hide it. A missing mart,
    a missing column, or a duplicate grain key raises ValueError.
    """
    newest = conn.execute(
        "SELECT MAX(date_value) AS d FROM dim_date").fetchone()["d"]
    if newest is None:
        raise ValueError("no usage dates loaded; cannot judge freshness")
    lag_days = (date.fromisoformat(run_date)
                - date.fromisoformat(newest)).days
    descriptors = []
    for spec in BI_DATASETS:
        mart = spec["source_mart"]
        columns = _mart_columns(conn, mart)
        missing = [c for c in spec["grain"] + spec["measures"]
                   if c not in columns]
        if missing:
            raise ValueError(
                f"mart {mart!r} is missing column(s): {missing}")
        rows = _check_grain_unique(conn, mart, spec["grain"])
        descriptors.append({
            "name": spec["name"],
            "source_mart": mart,
            "bi_tools": spec["bi_tools"],
            "description": spec["description"],
            "grain": spec["grain"],
            "columns": columns,
            "measures": spec["measures"],
            "sql": dataset_sql(spec),
            "row_count": rows,
            "newest_usage_date": newest,
            "freshness_lag_days": lag_days,
            "fresh": lag_days <= sla_days,
        })
    return descriptors
