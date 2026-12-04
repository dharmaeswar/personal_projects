import pytest

from sync_cost.connectors import Connector, Registry, TableSync


def table(**overrides):
    base = dict(name="accounts", row_count=1000, change_rate_per_sync=0.01,
                columns=["id", "email", "updated_at"],
                pii_columns=["email"])
    base.update(overrides)
    return TableSync(**base)


def test_valid_table_has_no_errors():
    assert table().validate() == []


def test_negative_row_count_is_an_error():
    assert any("negative" in e for e in table(row_count=-5).validate())


def test_change_rate_outside_0_1_is_an_error():
    assert table(change_rate_per_sync=1.5).validate()
    assert table(change_rate_per_sync=-0.1).validate()


def test_unknown_sync_mode_is_an_error():
    assert table(sync_mode="hourly").validate()


def test_frequency_below_five_minutes_is_an_error():
    assert table(sync_frequency_minutes=1).validate()


def test_blocked_column_not_in_table_is_an_error():
    errors = table(blocked_columns=["not_a_column"]).validate()
    assert any("blocked column" in e for e in errors)


def test_pii_column_neither_synced_nor_blocked_is_an_error():
    errors = table(pii_columns=["ssn"]).validate()
    assert any("PII column" in e for e in errors)


def test_pii_column_blocked_is_fine():
    assert table(blocked_columns=["email"],
                 pii_columns=["email"]).validate() == []


def test_synced_columns_excludes_blocked():
    t = table(blocked_columns=["email"])
    assert t.synced_columns() == ["id", "updated_at"]


def test_syncs_per_month_for_hourly_table():
    assert table(sync_frequency_minutes=60).syncs_per_month() == 720


def test_connector_requires_tables():
    assert Connector(name="crm", source_type="saas").validate()


def test_connector_rejects_unknown_source_type():
    errors = Connector(name="crm", source_type="carrier-pigeon",
                       tables=[table()]).validate()
    assert any("source_type" in e for e in errors)


def test_connector_rejects_duplicate_table_names():
    errors = Connector(name="crm", source_type="saas",
                       tables=[table(), table()]).validate()
    assert any("duplicate table" in e for e in errors)


def test_registry_rejects_duplicate_connector():
    registry = Registry()
    registry.add(Connector(name="crm", source_type="saas",
                           tables=[table()]))
    with pytest.raises(ValueError, match="already registered"):
        registry.add(Connector(name="crm", source_type="saas",
                               tables=[table()]))


def test_registry_rejects_invalid_connector():
    registry = Registry()
    with pytest.raises(ValueError, match="invalid connector"):
        registry.add(Connector(name="bad", source_type="saas",
                               tables=[table(sync_mode="nope")]))


def test_registry_enabled_filters_disabled():
    registry = Registry()
    registry.add(Connector(name="on", source_type="saas",
                           tables=[table()]))
    registry.add(Connector(name="off", source_type="saas",
                           tables=[table()], enabled=False))
    assert [c.name for c in registry.enabled()] == ["on"]
    assert registry.table_count() == 2
    assert registry.get("missing") is None
