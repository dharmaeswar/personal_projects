import pytest

from payments_api.network_devices import (
    DeviceStore,
    DeviceValidationError,
    validate_device,
    validate_heartbeat,
)

GOOD = {"name": "core-rtr-1", "device_type": "router", "site": "SJC", "management_ip": "10.0.0.1"}


def test_register_and_get():
    store = DeviceStore()
    d = store.register(validate_device(GOOD))
    assert d["status"] == "offline" and d["heartbeat_count"] == 0
    assert store.get(d["id"])["name"] == "core-rtr-1"
    assert store.get("dev_999999") is None


def test_duplicate_ip_rejected():
    store = DeviceStore()
    store.register(validate_device(GOOD))
    with pytest.raises(DeviceValidationError):
        store.register(validate_device({**GOOD, "name": "other"}))


@pytest.mark.parametrize("patch", [
    {"name": ""}, {"device_type": "printer"}, {"site": ""},
    {"management_ip": "not-an-ip"}, {"management_ip": "999.1.1.1"},
])
def test_validate_device_rejects(patch):
    with pytest.raises(DeviceValidationError):
        validate_device({**GOOD, **patch})


def test_heartbeat_updates_status():
    store = DeviceStore()
    d = store.register(validate_device(GOOD))
    out = store.heartbeat(d["id"], validate_heartbeat({"status": "online", "cpu_percent": 42}))
    assert out["status"] == "online" and out["heartbeat_count"] == 1
    assert store.heartbeat("dev_999999", validate_heartbeat({"status": "online"})) is None


@pytest.mark.parametrize("payload", [{"status": "up"}, {"status": "online", "cpu_percent": 101},
                                     {"status": "online", "cpu_percent": -1}])
def test_validate_heartbeat_rejects(payload):
    with pytest.raises(DeviceValidationError):
        validate_heartbeat(payload)


def test_fleet_summary():
    store = DeviceStore()
    a = store.register(validate_device(GOOD))
    store.register(validate_device({**GOOD, "name": "sw-1", "device_type": "switch",
                                    "management_ip": "10.0.0.2"}))
    store.heartbeat(a["id"], validate_heartbeat({"status": "online"}))
    s = store.fleet_summary()
    assert s["total_devices"] == 2 and s["by_status"]["online"] == 1
    assert s["by_site"] == {"SJC": 2} and s["online_rate"] == 0.5


def test_empty_fleet_summary():
    assert DeviceStore().fleet_summary()["online_rate"] == 0.0
