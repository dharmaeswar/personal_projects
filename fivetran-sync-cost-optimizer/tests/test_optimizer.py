from sync_cost.connectors import Connector, Registry, TableSync
from sync_cost.optimizer import (
    optimize, recommend_block_unused_columns, recommend_frequency,
    recommend_incremental, recommend_pause_idle, total_projected_saving,
)


def table(name="t", rows=10_000, change=0.001, mode="incremental",
          freq=15, watermark="updated_at"):
    return TableSync(name=name, row_count=rows, change_rate_per_sync=change,
                     sync_mode=mode, sync_frequency_minutes=freq,
                     columns=["id", "value", "updated_at"],
                     watermark_column=watermark)


def test_frequency_recommendation_fires_for_slow_frequent_table():
    recs = recommend_frequency(table(), "crm")
    assert len(recs) == 1
    # 15-min cadence: 10 rows/sync x 2,880 syncs, capped at 10,000 MAR = $10.
    # 360-min cadence: 10 rows/sync x 120 syncs = 1,200 MAR = $1.20.
    assert recs[0].monthly_saving_usd == 8.80
    assert "360 minutes" in recs[0].action
    assert recs[0].risk == "low"


def test_frequency_recommendation_skips_fast_changing_table():
    assert recommend_frequency(table(change=0.05), "crm") == []


def test_frequency_recommendation_skips_already_slow_table():
    assert recommend_frequency(table(freq=360), "crm") == []


def test_incremental_recommendation_fires_for_full_refresh():
    recs = recommend_incremental(
        table(rows=1_000, mode="full", freq=60, change=0.01), "crm")
    assert len(recs) == 1
    # Full: 1,000 rows x 720 syncs = $720. Incremental: 10/sync, capped
    # at 1,000 MAR = $1. Saving $719.
    assert recs[0].monthly_saving_usd == 719.00
    assert recs[0].risk == "medium"


def test_incremental_recommendation_needs_a_watermark():
    assert recommend_incremental(
        table(mode="full", watermark=None), "crm") == []


def test_incremental_recommendation_skips_incremental_tables():
    assert recommend_incremental(table(), "crm") == []


def test_block_unused_columns_fires_only_for_synced_unused():
    recs = recommend_block_unused_columns(
        table(), "crm", ["value", "not_a_column"])
    assert len(recs) == 1
    assert "value" in recs[0].action
    assert "not_a_column" not in recs[0].action
    assert recs[0].monthly_saving_usd == 0.0


def test_block_unused_columns_skips_when_nothing_to_block():
    assert recommend_block_unused_columns(table(), "crm", []) == []


def test_pause_recommendation_fires_for_idle_table():
    recs = recommend_pause_idle(table(), "crm", 45)
    assert len(recs) == 1
    assert recs[0].monthly_saving_usd == 10.00
    assert "Pause" in recs[0].action


def test_pause_recommendation_skips_recently_used_table():
    assert recommend_pause_idle(table(), "crm", 10) == []
    assert recommend_pause_idle(table(), "crm", None) == []


def test_optimize_keeps_only_best_cost_fix_per_table():
    registry = Registry()
    registry.add(Connector(name="crm", source_type="saas",
                           tables=[table(mode="full", rows=1_000,
                                         change=0.01, freq=15)]))
    recs = optimize(registry)
    # Both frequency and incremental fixes apply to this table; only the
    # bigger saving (incremental: $2,880 full-refresh cost down to $1) is
    # kept, so no double-counting.
    assert len(recs) == 1
    assert recs[0].monthly_saving_usd == 2879.00


def test_optimize_sorts_biggest_saving_first_and_sums():
    registry = Registry()
    registry.add(Connector(name="crm", source_type="saas", tables=[
        table("slow", freq=15),
        table("idle", rows=1_000, change=0.01, freq=60),
    ]))
    recs = optimize(registry, idle_days={("crm", "idle"): 40})
    savings = [r.monthly_saving_usd for r in recs]
    assert savings == sorted(savings, reverse=True)
    assert total_projected_saving(recs) == round(sum(savings), 2)
