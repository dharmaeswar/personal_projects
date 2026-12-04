"""Cost-optimization recommendations for managed-ELT syncs.

Each rule looks at one setting that drives MAR and cost, and proposes a
concrete change with a projected monthly saving computed from the same
cost model that prices the platform today. A recommendation never fires
when the change would break a stated need: tables that change fast keep
their frequency, and a table is only moved to incremental sync when it
has a watermark column to sync on.
"""

from __future__ import annotations

from dataclasses import dataclass

from .connectors import Connector, Registry, TableSync
from .cost_model import table_cost_usd, table_mar

# A table is "slow-changing" when under 1% of its rows change per sync.
SLOW_CHANGE_RATE = 0.01
# Frequencies at or below this are already cheap; do not tune further.
MIN_FREQUENCY_MINUTES = 360


@dataclass
class Recommendation:
    connector: str
    table: str
    action: str
    reason: str
    monthly_saving_usd: float
    risk: str  # low | medium

    def as_dict(self) -> dict:
        return {
            "connector": self.connector,
            "table": self.table,
            "action": self.action,
            "reason": self.reason,
            "monthly_saving_usd": round(self.monthly_saving_usd, 2),
            "risk": self.risk,
        }


def _cost_with(table: TableSync, **overrides) -> float:
    """Cost of a table after applying setting overrides (no mutation)."""
    import copy

    changed = copy.copy(table)
    for key, value in overrides.items():
        setattr(changed, key, value)
    return table_cost_usd(changed)


def recommend_frequency(table: TableSync, connector: str) -> list:
    """Slow-changing tables synced often can sync less often."""
    if table.sync_frequency_minutes >= MIN_FREQUENCY_MINUTES:
        return []
    if table.change_rate_per_sync >= SLOW_CHANGE_RATE:
        return []
    current = table_cost_usd(table)
    slower = _cost_with(table, sync_frequency_minutes=MIN_FREQUENCY_MINUTES)
    saving = current - slower
    if saving <= 0:
        return []
    return [Recommendation(
        connector=connector,
        table=table.name,
        action=f"Lower sync frequency to every {MIN_FREQUENCY_MINUTES} minutes",
        reason=(
            f"only {table.change_rate_per_sync:.1%} of rows change per sync, "
            f"yet the table syncs every {table.sync_frequency_minutes} minutes"
        ),
        monthly_saving_usd=saving,
        risk="low",
    )]


def recommend_incremental(table: TableSync, connector: str) -> list:
    """Full-refresh tables with a watermark can switch to incremental."""
    if table.sync_mode != "full":
        return []
    if not table.watermark_column:
        return []
    current = table_cost_usd(table)
    incremental = _cost_with(table, sync_mode="incremental")
    saving = current - incremental
    if saving <= 0:
        return []
    return [Recommendation(
        connector=connector,
        table=table.name,
        action="Switch sync mode from full refresh to incremental",
        reason=(
            f"full refresh re-syncs all {table.row_count:,} rows every sync; "
            f"the {table.watermark_column!r} watermark supports incremental sync"
        ),
        monthly_saving_usd=saving,
        risk="medium",
    )]


def recommend_block_unused_columns(table: TableSync, connector: str,
                                   unused_columns: list) -> list:
    """Columns nobody queries should be blocked from syncing.

    Blocking a column does not change the MAR row count in this model, so
    the saving is reported as 0 and the value is warehouse storage and
    downstream scan cost, not sync cost. The recommendation is still worth
    making: it is the cheapest PII and cost control available.
    """
    blockable = [c for c in unused_columns if c in table.synced_columns()]
    if not blockable:
        return []
    return [Recommendation(
        connector=connector,
        table=table.name,
        action=f"Block unused columns from sync: {', '.join(blockable)}",
        reason="columns are synced but no dashboard or model reads them",
        monthly_saving_usd=0.0,
        risk="low",
    )]


def recommend_pause_idle(table: TableSync, connector: str,
                         days_since_last_successful_sync: int | None) -> list:
    """A table with no successful sync in 30 days is idle; pause it."""
    if days_since_last_successful_sync is None:
        return []
    if days_since_last_successful_sync < 30:
        return []
    current = table_cost_usd(table)
    if current <= 0:
        return []
    return [Recommendation(
        connector=connector,
        table=table.name,
        action="Pause the sync until the table is needed again",
        reason=(
            f"no successful sync in {days_since_last_successful_sync} days; "
            "the table still accrues sync cost while idle"
        ),
        monthly_saving_usd=current,
        risk="low",
    )]


def optimize(registry: Registry, unused_columns: dict | None = None,
             idle_days: dict | None = None) -> list:
    """All recommendations across the platform, biggest saving first.

    ``unused_columns`` maps (connector, table) -> list of unused columns.
    ``idle_days`` maps (connector, table) -> days since last good sync.

    Frequency, incremental-mode and pause recommendations all change the
    same sync, so only the biggest-saving one is kept per table — adding
    them would double-count the same dollars. Column-blocking
    recommendations are independent (they save storage/scan cost, not
    sync cost) and are always kept alongside.
    """
    unused_columns = unused_columns or {}
    idle_days = idle_days or {}
    cost_recs: dict = {}
    block_recs = []
    for connector in registry.enabled():
        for table in connector.tables:
            key = (connector.name, table.name)
            for rec in (recommend_frequency(table, connector.name)
                        + recommend_incremental(table, connector.name)
                        + recommend_pause_idle(
                            table, connector.name, idle_days.get(key))):
                best = cost_recs.get(key)
                if best is None or rec.monthly_saving_usd > \
                        best.monthly_saving_usd:
                    cost_recs[key] = rec
            block_recs.extend(recommend_block_unused_columns(
                table, connector.name, unused_columns.get(key, [])))
    found = list(cost_recs.values()) + block_recs
    found.sort(key=lambda r: r.monthly_saving_usd, reverse=True)
    return found


def total_projected_saving(recommendations: list) -> float:
    return round(sum(r.monthly_saving_usd for r in recommendations), 2)
