import pytest

from connectivity.store import Store


@pytest.fixture
def store():
    return Store()


def test_register_and_get_device(store):
    device = store.register_device("DV-1", "da Vinci Xi", "Sunnyvale OR-3")
    assert device["device_id"] == "DV-1"
    assert device["model"] == "da Vinci Xi"
    assert store.get_device("DV-1")["status"] == "registered"
    assert store.get_device("missing") is None


def test_config_versioning(store):
    store.register_device("DV-1", "da Vinci Xi")
    assert store.put_config("DV-1", {"interval": 30}) == 1
    assert store.put_config("DV-1", {"interval": 15}) == 2
    latest = store.get_config("DV-1")
    assert latest["version"] == 2 and latest["config"]["interval"] == 15
    first = store.get_config("DV-1", version=1)
    assert first["config"]["interval"] == 30
    assert [h["version"] for h in store.config_history("DV-1")] == [1, 2]


def test_telemetry_idempotent_retry(store):
    store.register_device("DV-1", "da Vinci Xi")
    samples = [{"metric": "temp", "value": 36.4, "recorded_at": 1000},
               {"metric": "temp", "value": 36.6, "recorded_at": 1030}]
    assert store.ingest_telemetry("DV-1", samples, "batch-1") == 2
    # Same batch retried with the same idempotency key: nothing re-inserted.
    assert store.ingest_telemetry("DV-1", samples, "batch-1") == 0
    assert store.telemetry_count("DV-1") == 2
    # A new key inserts again.
    assert store.ingest_telemetry("DV-1", samples, "batch-2") == 2
    latest = store.latest_telemetry("DV-1", "temp", limit=1)
    assert latest[0]["value"] == 36.6


def test_logs_and_audit(store):
    store.register_device("DV-1", "da Vinci Xi")
    assert store.ingest_logs("DV-1", [
        {"level": "INFO", "message": "boot"},
        {"level": "ERROR", "message": "sensor fault"}]) == 2
    assert store.log_count("DV-1") == 2
    store.put_config("DV-1", {"interval": 30}, actor="gateway")
    entries = store.audit_entries("DV-1")
    assert any(e["action"] == "config.update" for e in entries)
    assert entries[0]["actor"] == "gateway"


def test_command_lifecycle(store):
    store.register_device("DV-1", "da Vinci Xi")
    command_id = store.enqueue_command("DV-1", "apply_config",
                                       {"version": 2})
    pending = store.pending_commands("DV-1")
    assert len(pending) == 1 and pending[0]["id"] == command_id
    assert pending[0]["payload"] == {"version": 2}
    assert store.ack_command(command_id, "DV-1") is True
    assert store.pending_commands("DV-1") == []
    # Acking twice fails: the command is no longer pending.
    assert store.ack_command(command_id, "DV-1") is False
