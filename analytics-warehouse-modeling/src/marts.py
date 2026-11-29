"""BI-ready marts built on top of the analytics warehouse.

Added Nov 29, 2026 for the New York Life Senior Associate, Analytics
Engineer role (Req 95442): the warehouse's star schema is the modelling
layer; these marts are the consumption layer a BI tool (Looker / Tableau)
reads directly — one row per grain, measures pre-aggregated, grain and
tests documented in ``models/models.yml`` (dbt-style schema file).

Marts (all rebuilt from scratch on every run, so a re-run can never
double-count — the same idempotency rule as the fact load):

- ``mart_service_adoption`` — monthly adoption by service + region:
  active days, distinct accounts, total usage, total cost. Grain:
  one row per (year, month, service_code, tier, region_code) — tier is
  in the grain because an SCD2 tier change mid-month must not merge
  two price versions into one row.
- ``mart_cost_by_tier`` — cost and usage by pricing tier x account
  type, with each row's share of total cost. Grain: one row per
  (tier, account_type). Feeds a cost-breakdown dashboard.
- ``mart_data_quality`` — one row per quality check per run (name,
  pass/fail, details). Feeds a data-quality dashboard; a failing check
  shows up as a row here, never as a silent gap.

Every mart reads only from the modelled star schema (fact + dims),
never from raw events — so a dashboard can only ever see data that
passed the contracts, the load, and the quality checks.
"""
from __future__ import annotations

import sqlite3

MART_DDL = """
CREATE TABLE IF NOT EXISTS mart_service_adoption (
    year              INTEGER NOT NULL,
    month             INTEGER NOT NULL,
    service_code      TEXT NOT NULL,
    service_name      TEXT NOT NULL,
    tier              TEXT NOT NULL,
    region_code       TEXT NOT NULL,
    region_name       TEXT NOT NULL,
    active_days       INTEGER NOT NULL,
    distinct_accounts INTEGER NOT NULL,
    total_usage       REAL NOT NULL,
    total_cost_usd    REAL NOT NULL,
    PRIMARY KEY (year, month, service_code, tier, region_code)
);

CREATE TABLE IF NOT EXISTS mart_cost_by_tier (
    tier                TEXT NOT NULL,
    account_type        TEXT NOT NULL,
    total_usage         REAL NOT NULL,
    total_cost_usd      REAL NOT NULL,
    avg_daily_cost_usd  REAL NOT NULL,
    pct_of_total_cost   REAL NOT NULL,
    PRIMARY KEY (tier, account_type)
);

CREATE TABLE IF NOT EXISTS mart_data_quality (
    run_date   TEXT NOT NULL,
    check_name TEXT NOT NULL,
    passed     INTEGER NOT NULL,  -- 1 = pass, 0 = fail
    details    TEXT NOT NULL,
    PRIMARY KEY (run_date, check_name)
);
"""

MART_QUERIES = {
    "mart_service_adoption": """
        SELECT d.year, d.month, s.service_code, s.service_name, s.tier,
               r.region_code, r.region_name,
               COUNT(*) AS active_days,
               COUNT(DISTINCT f.account_key) AS distinct_accounts,
               SUM(f.usage_qty) AS total_usage,
               SUM(f.cost_usd) AS total_cost_usd
        FROM fact_service_usage f
        JOIN dim_date d    ON d.date_key = f.date_key
        JOIN dim_service s ON s.service_key = f.service_key
        JOIN dim_region r  ON r.region_key = f.region_key
        GROUP BY d.year, d.month, s.service_code, s.service_name, s.tier,
                 r.region_code, r.region_name
    """,
    "mart_cost_by_tier": """
        SELECT s.tier, a.account_type,
               SUM(f.usage_qty) AS total_usage,
               SUM(f.cost_usd) AS total_cost_usd,
               ROUND(AVG(f.cost_usd), 2) AS avg_daily_cost_usd,
               ROUND(100.0 * SUM(f.cost_usd) /
                     (SELECT SUM(cost_usd) FROM fact_service_usage), 2)
                   AS pct_of_total_cost
        FROM fact_service_usage f
        JOIN dim_service s ON s.service_key = f.service_key
        JOIN dim_account a ON a.account_key = f.account_key
        GROUP BY s.tier, a.account_type
    """,
}


def build_marts(conn: sqlite3.Connection, checks: list[dict],
                run_date: str) -> dict[str, int]:
    """(Re)build every mart from the star schema; return row counts."""
    conn.executescript(MART_DDL)
    for name in ("mart_service_adoption", "mart_cost_by_tier",
                 "mart_data_quality"):
        conn.execute(f"DELETE FROM {name}")
    counts: dict[str, int] = {}
    for name, sql in MART_QUERIES.items():
        conn.execute(f"INSERT INTO {name} {sql}")
        counts[name] = conn.execute(
            f"SELECT COUNT(*) AS n FROM {name}").fetchone()["n"]
    conn.executemany(
        "INSERT INTO mart_data_quality (run_date, check_name, passed, details)"
        " VALUES (?, ?, ?, ?)",
        [(run_date, c["name"], 1 if c["passed"] else 0, c["details"])
         for c in checks],
    )
    counts["mart_data_quality"] = len(checks)
    conn.commit()
    return counts
