import copy
import json

import pytest

from ssd_tool.device import DeviceLoadError, load_device, parse_device

HEALTHY = {
    "identify": {
        "model_number": "SanDisk Ultra 3D NVMe 2TB",
        "serial_number": "SD25A001234",
        "firmware_revision": "211070WD",
        "capacity_bytes": 2000398934016,
        "namespaces": 1,
        "pci_vendor_id": "0x15b7",
        "controller_type": "Client",
    },
    "health": {
        "temperature_kelvin": 318,
        "percentage_used": 12,
        "media_errors": 0,
        "power_on_hours": 1840,
        "power_cycles": 312,
        "unsafe_shutdowns": 2,
        "data_units_read": 48210,
        "data_units_written": 31980,
        "host_read_commands": 15234011,
        "host_write_commands": 9842103,
    },
}


def test_parse_healthy_fixture(tmp_path):
    path = tmp_path / "drive.json"
    path.write_text(json.dumps(HEALTHY))
    device = load_device(path)
    assert device.model == "SanDisk Ultra 3D NVMe 2TB"
    assert device.temperature_celsius == 45
    assert device.is_enterprise is False
    assert device.source_path == str(path)


def test_parse_enterprise_flag():
    raw = copy.deepcopy(HEALTHY)
    raw["identify"]["controller_type"] = "Enterprise"
    assert parse_device(raw).is_enterprise is True


def test_missing_identify_rejected():
    raw = copy.deepcopy(HEALTHY)
    del raw["identify"]
    with pytest.raises(DeviceLoadError):
        parse_device(raw)


def test_missing_model_rejected():
    raw = copy.deepcopy(HEALTHY)
    raw["identify"]["model_number"] = ""
    with pytest.raises(DeviceLoadError):
        parse_device(raw)


def test_bad_capacity_rejected():
    raw = copy.deepcopy(HEALTHY)
    raw["identify"]["capacity_bytes"] = 0
    with pytest.raises(DeviceLoadError):
        parse_device(raw)


def test_negative_health_value_rejected():
    raw = copy.deepcopy(HEALTHY)
    raw["health"]["media_errors"] = -1
    with pytest.raises(DeviceLoadError):
        parse_device(raw)


def test_percentage_used_out_of_range_rejected():
    raw = copy.deepcopy(HEALTHY)
    raw["health"]["percentage_used"] = 300
    with pytest.raises(DeviceLoadError):
        parse_device(raw)


def test_temperature_out_of_range_rejected():
    raw = copy.deepcopy(HEALTHY)
    raw["health"]["temperature_kelvin"] = 150
    with pytest.raises(DeviceLoadError):
        parse_device(raw)


def test_unreadable_file_rejected(tmp_path):
    with pytest.raises(DeviceLoadError):
        load_device(tmp_path / "missing.json")


def test_malformed_json_rejected(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("{not json")
    with pytest.raises(DeviceLoadError):
        load_device(path)
