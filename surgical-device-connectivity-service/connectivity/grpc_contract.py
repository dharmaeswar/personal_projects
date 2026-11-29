"""gRPC service contract for device connectivity (proto + implementation).

The versioned contract lives in ``proto/device_connectivity.proto``.
This module implements the same method signatures against the relational
store, so the contract is exercised by tests exactly as the REST API is.
Honest note: real gRPC transport needs ``grpcio`` and generated stubs;
this project ships the .proto contract and an in-process implementation
of it, with the REST service (service.py) as the runnable transport.
The method names, request fields, and response shapes match the .proto.
"""
import json
import os

PROTO_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "proto", "device_connectivity.proto")


def load_proto():
    """Return the .proto contract text."""
    with open(PROTO_PATH, encoding="utf-8") as fh:
        return fh.read()


class DeviceConnectivityService:
    """In-process implementation of the DeviceConnectivity gRPC service."""

    def __init__(self, store):
        self.store = store

    def register_device(self, request):
        return self.store.register_device(
            request["device_id"], request.get("model", "unknown"),
            request.get("site"))

    def get_device_config(self, request):
        version = request.get("version") or None
        config = self.store.get_config(request["device_id"], version)
        if config is None:
            return None
        return {
            "device_id": config["device_id"],
            "version": config["version"],
            "config_json": json.dumps(config["config"]),
        }

    def update_device_config(self, request):
        config = json.loads(request["config_json"])
        version = self.store.put_config(request["device_id"], config)
        return {
            "device_id": request["device_id"],
            "version": version,
            "config_json": request["config_json"],
        }

    def stream_telemetry(self, samples):
        """Client-streaming ingest; returns an IngestSummary dict."""
        if not samples:
            return {"inserted": 0, "duplicates_skipped": 0}
        device_id = samples[0]["device_id"]
        key = samples[0].get("idempotency_key")
        inserted = self.store.ingest_telemetry(device_id, samples, key)
        return {"inserted": inserted,
                "duplicates_skipped": len(samples) - inserted}

    def stream_logs(self, entries):
        if not entries:
            return {"inserted": 0, "duplicates_skipped": 0}
        device_id = entries[0]["device_id"]
        count = self.store.ingest_logs(device_id, entries)
        return {"inserted": count, "duplicates_skipped": 0}

    def send_command(self, request):
        payload = json.loads(request.get("payload_json") or "{}")
        command_id = self.store.enqueue_command(
            request["device_id"], request["command"], payload)
        return {
            "id": command_id,
            "device_id": request["device_id"],
            "command": request["command"],
            "payload_json": request.get("payload_json") or "{}",
            "status": "pending",
        }

    def list_pending_commands(self, request):
        commands = self.store.pending_commands(request["device_id"])
        return {"commands": [
            {
                "id": c["id"],
                "device_id": c["device_id"],
                "command": c["command"],
                "payload_json": json.dumps(c["payload"]),
                "status": c["status"],
            } for c in commands
        ]}

    def ack_command(self, request):
        acked = self.store.ack_command(request["command_id"], request["device_id"])
        return {"acked": acked}
