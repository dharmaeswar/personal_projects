import json

import pytest

from connectivity.grpc_contract import (DeviceConnectivityService,
                                        load_proto)
from connectivity.store import Store


@pytest.fixture
def grpc():
    return DeviceConnectivityService(Store())


def test_proto_contract_declares_service_and_methods():
    proto = load_proto()
    assert "service DeviceConnectivity" in proto
    for method in ("RegisterDevice", "GetDeviceConfig", "UpdateDeviceConfig",
                   "StreamTelemetry", "StreamLogs", "SendCommand",
                   "ListPendingCommands", "AckCommand"):
        assert "rpc %s" % method in proto


def test_register_and_config_roundtrip(grpc):
    device = grpc.register_device({"device_id": "DV-3", "model": "da Vinci 5",
                                   "site": "Sunnyvale"})
    assert device["device_id"] == "DV-3"
    config = grpc.update_device_config(
        {"device_id": "DV-3", "config_json": json.dumps({"interval": 30})})
    assert config["version"] == 1
    fetched = grpc.get_device_config({"device_id": "DV-3", "version": 0})
    assert json.loads(fetched["config_json"]) == {"interval": 30}
    assert grpc.get_device_config({"device_id": "missing"}) is None


def test_stream_telemetry_summary_counts_duplicates(grpc):
    grpc.register_device({"device_id": "DV-3", "model": "da Vinci 5"})
    samples = [{"device_id": "DV-3", "metric": "temp", "value": 36.4,
                "recorded_at": 1000, "idempotency_key": "g1"},
               {"device_id": "DV-3", "metric": "temp", "value": 36.6,
                "recorded_at": 1030, "idempotency_key": "g1"}]
    summary = grpc.stream_telemetry(samples)
    assert summary == {"inserted": 2, "duplicates_skipped": 0}
    summary = grpc.stream_telemetry(samples)
    assert summary == {"inserted": 0, "duplicates_skipped": 2}
    assert grpc.stream_telemetry([]) == {"inserted": 0,
                                         "duplicates_skipped": 0}


def test_command_flow_over_grpc_contract(grpc):
    grpc.register_device({"device_id": "DV-3", "model": "da Vinci 5"})
    sent = grpc.send_command({"device_id": "DV-3", "command": "apply_config",
                              "payload_json": json.dumps({"version": 1})})
    assert sent["status"] == "pending"
    pending = grpc.list_pending_commands({"device_id": "DV-3"})
    assert len(pending["commands"]) == 1
    acked = grpc.ack_command({"command_id": sent["id"], "device_id": "DV-3"})
    assert acked == {"acked": True}
    assert grpc.list_pending_commands({"device_id": "DV-3"})["commands"] == []
