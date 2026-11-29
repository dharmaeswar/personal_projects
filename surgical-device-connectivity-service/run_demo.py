"""End-to-end demo: REST API + WebSocket channel + gRPC contract.

Starts the service on an ephemeral port, registers a device, versions
its configuration, ingests telemetry (twice with the same idempotency
key to show the retry is deduplicated), enqueues and acknowledges a
command, then opens a WebSocket device channel and streams telemetry.
Prints a short report of what landed where.
"""
import base64
import http.client
import json
import os
import socket
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from connectivity.service import ConnectivityService
from connectivity.store import Store
from connectivity.websocket import DeviceChannelServer, encode_text_frame


def _ws_client(port):
    sock = socket.create_connection(("127.0.0.1", port))
    key = base64.b64encode(b"demo-client-key-1234").decode()
    sock.sendall((
        "GET /channel HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\n"
        "Connection: Upgrade\r\nSec-WebSocket-Key: %s\r\n"
        "Sec-WebSocket-Version: 13\r\n\r\n" % key).encode())
    response = b""
    while b"\r\n\r\n" not in response:
        response += sock.recv(4096)
    assert b"101 Switching Protocols" in response, response
    return sock


def _ws_send(sock, payload):
    data = payload.encode()
    mask = b"\x01\x02\x03\x04"
    header = bytearray([0x81])
    length = len(data)
    if length < 126:
        header.append(0x80 | length)
    elif length < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack(">H", length))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack(">Q", length))
    header.extend(mask)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    sock.sendall(bytes(header) + masked)


def _ws_recv(sock):
    header = sock.recv(2)
    length = header[1] & 0x7F
    payload = sock.recv(length)
    return payload.decode()


def main():
    store = Store()
    service = ConnectivityService(store=store, secret="demo-secret")
    service.register_client(
        "field-gateway", "gateway-secret",
        ["devices:read", "devices:write", "telemetry:write",
         "logs:write", "commands:read", "commands:write"])
    service.start()
    channel = DeviceChannelServer(store, heartbeat_seconds=60).start()
    port = service.actual_port
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)

    def call(method, path, body=None, token=None, headers=None):
        hdrs = {"Content-Type": "application/json"}
        if token:
            hdrs["Authorization"] = "Bearer " + token
        if headers:
            hdrs.update(headers)
        conn.request(method, path, json.dumps(body) if body is not None else None, hdrs)
        resp = conn.getresponse()
        return resp.status, json.loads(resp.read() or b"{}")

    status, health = call("GET", "/health")
    assert status == 200, health
    status, token_body = call("POST", "/v1/token", {
        "client_id": "field-gateway", "client_secret": "gateway-secret"})
    assert status == 200, token_body
    token = token_body["access_token"]

    status, device = call("POST", "/v1/devices", {
        "device_id": "DV-1042", "model": "da Vinci Xi", "site": "Sunnyvale OR-3"},
        token=token)
    assert status == 201, device

    status, cfg = call("PUT", "/v1/devices/DV-1042/config", {
        "config": {"telemetry_interval_s": 30, "log_level": "INFO",
                   "firmware": "4.2.1"}}, token=token)
    assert status == 200 and cfg["version"] == 1, cfg
    status, cfg = call("PUT", "/v1/devices/DV-1042/config", {
        "config": {"telemetry_interval_s": 15, "log_level": "DEBUG",
                   "firmware": "4.2.1"}}, token=token)
    assert cfg["version"] == 2, cfg

    samples = [
        {"metric": "arm_temperature_c", "value": 36.4, "recorded_at": 1700000000},
        {"metric": "arm_temperature_c", "value": 36.6, "recorded_at": 1700000030},
        {"metric": "network_latency_ms", "value": 42.0, "recorded_at": 1700000030},
    ]
    status, ing = call("POST", "/v1/devices/DV-1042/telemetry",
                       {"samples": samples}, token=token,
                       headers={"Idempotency-Key": "batch-001"})
    assert ing["inserted"] == 3, ing
    # Same batch retried with the same idempotency key: nothing re-inserted.
    status, ing2 = call("POST", "/v1/devices/DV-1042/telemetry",
                        {"samples": samples}, token=token,
                        headers={"Idempotency-Key": "batch-001"})
    assert ing2["inserted"] == 0 and ing2["duplicates_skipped"] == 3, ing2

    status, logs = call("POST", "/v1/devices/DV-1042/logs", {
        "entries": [{"level": "INFO", "message": "calibration complete"}]},
        token=token)
    assert logs["inserted"] == 1, logs

    status, cmd = call("POST", "/v1/devices/DV-1042/commands",
                       {"command": "apply_config", "payload": {"version": 2}},
                       token=token)
    assert status == 201, cmd
    status, pending = call("GET", "/v1/devices/DV-1042/commands", token=token)
    assert len(pending["commands"]) == 1, pending
    status, ack = call("POST",
                       "/v1/devices/DV-1042/commands/%d/ack" % cmd["id"],
                       {}, token=token)
    assert ack["acked"] is True, ack

    # WebSocket device channel: hello, telemetry frame, welcome + ack back.
    sock = _ws_client(channel.actual_port)
    _ws_send(sock, json.dumps({"type": "hello", "device_id": "DV-1042",
                               "model": "da Vinci Xi", "site": "Sunnyvale OR-3"}))
    welcome = json.loads(_ws_recv(sock))
    assert welcome["type"] == "welcome", welcome
    _ws_send(sock, json.dumps({"type": "telemetry", "samples": [
        {"metric": "arm_temperature_c", "value": 36.5,
         "recorded_at": 1700000060}], "idempotency_key": "ws-batch-001"}))
    ack_msg = json.loads(_ws_recv(sock))
    assert ack_msg == {"type": "ack", "samples": 1}, ack_msg
    sock.close()

    status, metrics = call("GET", "/metrics")
    print("health:", health)
    print("device: DV-1042 (da Vinci Xi, Sunnyvale OR-3)")
    print("config versions stored: 2 (latest: telemetry_interval_s=15)")
    print("telemetry rows: %d (REST 3 + WebSocket 1, retry deduped 3)"
          % metrics["telemetry_rows"])
    print("log rows: %d" % metrics["log_rows"])
    print("commands: 1 enqueued, 1 acknowledged")
    print("audit entries for DV-1042: %d"
          % len(store.audit_entries("DV-1042")))
    print("websocket: hello -> welcome, telemetry -> ack")
    service.stop()
    channel.stop()


if __name__ == "__main__":
    main()
