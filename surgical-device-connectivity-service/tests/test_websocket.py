import base64
import json
import socket

import pytest

from connectivity.store import Store
from connectivity.websocket import (DeviceChannelServer, decode_frame,
                                    encode_text_frame, websocket_accept_key)


def test_accept_key_matches_rfc6455_example():
    # RFC 6455 section 1.3 worked example.
    assert websocket_accept_key("dGhlIHNhbXBsZSBub25jZQ==") == \
        "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="


def test_frame_roundtrip():
    frame = encode_text_frame('{"type": "hello"}')
    opcode, payload, consumed = decode_frame(frame)
    assert opcode == 0x1 and payload == b'{"type": "hello"}'
    assert consumed == len(frame)
    assert decode_frame(frame[:3]) is None  # incomplete frame


def _ws_handshake(port):
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    key = base64.b64encode(b"test-client-key-99").decode()
    sock.sendall((
        "GET /channel HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\n"
        "Connection: Upgrade\r\nSec-WebSocket-Key: %s\r\n"
        "Sec-WebSocket-Version: 13\r\n\r\n" % key).encode())
    response = b""
    while b"\r\n\r\n" not in response:
        response += sock.recv(4096)
    assert b"101 Switching Protocols" in response
    return sock


def _ws_send(sock, payload):
    data = payload.encode()
    mask = b"\x05\x06\x07\x08"
    header = bytearray([0x81, 0x80 | len(data)])
    header.extend(mask)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    sock.sendall(bytes(header) + masked)


def _ws_recv(sock):
    header = sock.recv(2)
    assert len(header) == 2
    length = header[1] & 0x7F
    return sock.recv(length).decode()


@pytest.fixture
def channel():
    store = Store()
    server = DeviceChannelServer(store, heartbeat_seconds=3600).start()
    yield server, store
    server.stop()


def test_hello_telemetry_roundtrip(channel):
    server, store = channel
    sock = _ws_handshake(server.actual_port)
    _ws_send(sock, json.dumps({"type": "hello", "device_id": "DV-7",
                               "model": "Ion", "site": "Sunnyvale"}))
    welcome = json.loads(_ws_recv(sock))
    assert welcome == {"type": "welcome", "device_id": "DV-7"}
    _ws_send(sock, json.dumps({"type": "telemetry", "samples": [
        {"metric": "temp", "value": 36.5, "recorded_at": 2000}],
        "idempotency_key": "ws-1"}))
    ack = json.loads(_ws_recv(sock))
    assert ack == {"type": "ack", "samples": 1}
    assert store.telemetry_count("DV-7") == 1
    assert store.get_device("DV-7")["model"] == "Ion"
    sock.close()


def test_server_pushes_queued_command(channel):
    server, store = channel
    sock = _ws_handshake(server.actual_port)
    _ws_send(sock, json.dumps({"type": "hello", "device_id": "DV-8"}))
    assert json.loads(_ws_recv(sock))["type"] == "welcome"
    server.push_command("DV-8", {"type": "command", "command": "apply_config",
                                 "payload": {"version": 3}})
    # Any next frame from the device flushes the queued push.
    _ws_send(sock, json.dumps({"type": "log", "entry": {
        "level": "INFO", "message": "heartbeat"}}))
    pushed = json.loads(_ws_recv(sock))
    assert pushed["command"] == "apply_config"
    assert pushed["payload"] == {"version": 3}
    sock.close()
