"""Tests for the consent store: defaults, updates, conflicts, erasure."""

import pytest

from consent.store import ConsentError, ConsentStore


@pytest.fixture
def store():
    return ConsentStore()


def test_eu_defaults_opt_out(store):
    record = store.create("u1", "EU")
    assert record.purposes["essential"] is True
    assert record.purposes["analytics"] is False
    assert record.purposes["marketing"] is False
    assert record.version == 1


def test_us_ca_defaults_opt_in_except_sharing(store):
    record = store.create("u2", "US-CA")
    assert record.purposes["analytics"] is True
    assert record.purposes["data_sharing"] is False


def test_create_with_overrides(store):
    record = store.create("u3", "EU", purposes={"analytics": True})
    assert record.purposes["analytics"] is True
    assert record.purposes["marketing"] is False


def test_duplicate_create_rejected(store):
    store.create("u4", "EU")
    with pytest.raises(ConsentError, match="already exists"):
        store.create("u4", "EU")


def test_unknown_region_rejected(store):
    with pytest.raises(ConsentError, match="unknown region"):
        store.create("u5", "XX")


def test_unknown_purpose_rejected(store):
    with pytest.raises(ConsentError, match="unknown purposes"):
        store.create("u6", "EU", purposes={"tracking": True})


def test_essential_cannot_switch_off(store):
    store.create("u7", "EU")
    with pytest.raises(ConsentError, match="essential"):
        store.update("u7", {"essential": False}, expected_version=1)


def test_update_bumps_version_and_logs_history(store):
    store.create("u8", "EU")
    updated = store.update("u8", {"analytics": True}, expected_version=1,
                           source="mobile")
    assert updated.version == 2
    assert updated.purposes["analytics"] is True
    assert updated.source == "mobile"
    assert len(updated.history) == 2
    assert updated.history[-1]["changed"] == {"analytics": True}


def test_stale_version_conflict_leaves_record_unchanged(store):
    store.create("u9", "EU")
    store.update("u9", {"analytics": True}, expected_version=1)
    with pytest.raises(ConsentError, match="version conflict"):
        store.update("u9", {"marketing": True}, expected_version=1)
    assert store.get("u9").purposes["marketing"] is False
    assert store.get("u9").version == 2


def test_update_missing_user_rejected(store):
    with pytest.raises(ConsentError, match="no consent record"):
        store.update("ghost", {"analytics": True}, expected_version=1)


def test_erase_turns_everything_off_but_keeps_history(store):
    store.create("u10", "US")
    store.update("u10", {"marketing": False}, expected_version=1)
    erased = store.erase("u10")
    assert all(v is False for v in erased.purposes.values())
    assert erased.version == 3
    assert erased.history[-1]["action"] == "erased"


def test_get_missing_returns_none(store):
    assert store.get("nobody") is None
