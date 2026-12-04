from sync_cost.connectors import Connector, Registry, TableSync
from sync_cost.cost_model import (
    connector_cost_usd, platform_cost_usd, table_cost_usd, table_mar,
    top_cost_tables,
)


def table(name="t", rows=10_000, change=0.001, mode="incremental",
          freq=60, columns=("id", "updated_at")):
    return TableSync(name=name, row_count=rows, change_rate_per_sync=change,
                     sync_mode=mode, sync_frequency_minutes=freq,
                     columns=list(columns))


def test_incremental_mar_caps_at_table_size():
    # 10 changed rows per sync x 720 syncs = 7,200 MAR, under the 10k cap.
    assert table_mar(table()) == 7_200
    assert table_cost_usd(table()) == 7.20


def test_incremental_mar_never_exceeds_row_count():
    # 100 changed rows per sync x 720 syncs would be 72,000; capped at 10k.
    assert table_mar(table(change=0.01)) == 10_000


def test_full_refresh_mar_is_whole_table_every_sync():
    # 1,000 rows x 30 daily syncs = 30,000 MAR, $30.00.
    assert table_mar(table(rows=1_000, mode="full", freq=1440)) == 30_000
    assert table_cost_usd(table(rows=1_000, mode="full", freq=1440)) == 30.00


def test_table_with_no_synced_columns_costs_nothing():
    t = table(columns=("id",), rows=5_000)
    t.blocked_columns = ["id"]
    assert table_mar(t) == 0
    assert table_cost_usd(t) == 0.0


def test_custom_rate_scales_cost():
    assert table_cost_usd(table(), rate_per_1000_mar_usd=2.0) == 14.40


def test_connector_breakdown_sums_tables():
    connector = Connector(name="crm", source_type="saas",
                          tables=[table("a"), table("b", change=0.01)])
    out = connector_cost_usd(connector)
    assert out["total_mar"] == 7_200 + 10_000
    assert out["total_cost_usd"] == 17.20
    assert len(out["tables"]) == 2


def test_platform_cost_excludes_disabled_connectors():
    registry = Registry()
    registry.add(Connector(name="on", source_type="saas",
                           tables=[table("a")]))
    registry.add(Connector(name="off", source_type="saas",
                           tables=[table("b")], enabled=False))
    out = platform_cost_usd(registry)
    assert out["total_mar"] == 7_200
    assert [c["connector"] for c in out["connectors"]] == ["on"]


def test_top_cost_tables_are_most_expensive_first():
    registry = Registry()
    registry.add(Connector(name="crm", source_type="saas", tables=[
        table("cheap"), table("pricey", change=0.01),
    ]))
    top = top_cost_tables(registry, limit=1)
    assert top[0]["table"] == "pricey"
    assert top[0]["cost_usd"] == 10.00
