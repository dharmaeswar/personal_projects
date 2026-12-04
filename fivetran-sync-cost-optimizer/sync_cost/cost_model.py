"""Monthly-active-row (MAR) cost model for managed-ELT syncs.

This is a transparent local model of how a Fivetran-style platform bills:
the platform charges for rows that are new, updated or deleted and actually
synced in a month (monthly active rows, MAR). It is NOT Fivetran's real
price list — the rate is a configurable parameter so the same code can be
re-run against any price the team is quoted. What the model does show,
honestly, is where the rows come from: which connector, which table, and
which setting (frequency, mode, blocked columns) drives the count.

Cost rules in this model:
- Incremental sync: each sync moves ``row_count * change_rate`` rows.
  MAR for the month is that per-sync count times the number of syncs,
  capped at ``row_count`` (a row counted once per sync at most).
- Full-refresh sync: every sync moves the whole table, so MAR is
  ``row_count * syncs_per_month``.
- Blocked columns do not change the row count, but a table with no synced
  columns left syncs nothing: MAR is 0 for it.
"""

from __future__ import annotations

from .connectors import Connector, Registry, TableSync

DEFAULT_RATE_PER_1000_MAR_USD = 1.0


def table_mar(table: TableSync, days: int = 30) -> int:
    """Monthly active rows for one table over ``days`` days."""
    if not table.synced_columns():
        return 0
    syncs = int(days * 24 * 60 / table.sync_frequency_minutes)
    if syncs <= 0:
        return 0
    if table.sync_mode == "full":
        return table.row_count * syncs
    changed_per_sync = int(table.row_count * table.change_rate_per_sync)
    return min(table.row_count, changed_per_sync * syncs)


def table_cost_usd(table: TableSync, rate_per_1000_mar_usd: float
                   = DEFAULT_RATE_PER_1000_MAR_USD, days: int = 30) -> float:
    """Estimated monthly cost of one table in USD."""
    mar = table_mar(table, days=days)
    return round(mar / 1000.0 * rate_per_1000_mar_usd, 2)


def connector_cost_usd(connector: Connector,
                       rate_per_1000_mar_usd: float
                       = DEFAULT_RATE_PER_1000_MAR_USD,
                       days: int = 30) -> dict:
    """Cost breakdown for one connector: total plus per-table rows."""
    tables = []
    total_mar = 0
    total_cost = 0.0
    for table in connector.tables:
        mar = table_mar(table, days=days)
        cost = table_cost_usd(table, rate_per_1000_mar_usd, days=days)
        tables.append({
            "table": table.name,
            "sync_mode": table.sync_mode,
            "sync_frequency_minutes": table.sync_frequency_minutes,
            "mar": mar,
            "cost_usd": cost,
        })
        total_mar += mar
        total_cost += cost
    return {
        "connector": connector.name,
        "enabled": connector.enabled,
        "total_mar": total_mar,
        "total_cost_usd": round(total_cost, 2),
        "tables": tables,
    }


def platform_cost_usd(registry: Registry,
                      rate_per_1000_mar_usd: float
                      = DEFAULT_RATE_PER_1000_MAR_USD,
                      days: int = 30) -> dict:
    """Whole-platform cost: totals plus one breakdown per connector."""
    connectors = []
    total_mar = 0
    total_cost = 0.0
    for connector in registry.enabled():
        breakdown = connector_cost_usd(connector, rate_per_1000_mar_usd,
                                       days=days)
        connectors.append(breakdown)
        total_mar += breakdown["total_mar"]
        total_cost += breakdown["total_cost_usd"]
    return {
        "total_mar": total_mar,
        "total_cost_usd": round(total_cost, 2),
        "connectors": connectors,
    }


def top_cost_tables(registry: Registry, limit: int = 5,
                    rate_per_1000_mar_usd: float
                    = DEFAULT_RATE_PER_1000_MAR_USD) -> list:
    """The most expensive tables on the platform, most expensive first."""
    rows = []
    for connector in registry.enabled():
        for table in connector.tables:
            rows.append({
                "connector": connector.name,
                "table": table.name,
                "mar": table_mar(table),
                "cost_usd": table_cost_usd(table, rate_per_1000_mar_usd),
            })
    rows.sort(key=lambda r: r["cost_usd"], reverse=True)
    return rows[:limit]
