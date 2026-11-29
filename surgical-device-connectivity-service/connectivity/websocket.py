"""Minimal WebSocket device-to-service channel (RFC 6455, stdlib only).

Devices in the field keep one long-lived WebSocket open to the service:
they stream telemetry frames, receive config updates and commands pushed
from the cloud, and answer server heartbeats. This module implements the
handshake and text-frame handling on raw sockets so the channel can be
tested without an external WebSocket library. Production would front
this with the same protocol on a managed gateway.
"""
import base64
import hashlib
import json
import socket
import struct
import threading
import time

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def websocket_accept_key(client_key):
    """The Sec-WebSocket-Accept value for a client's Sec-WebSocket-Key."""
    digest = hashlib.sha1((client_key + _WS_GUID).encode()).digest()
    return base64.b64encode(digest).decode("ascii")


def encode_text_frame(payload, opcode=0x1):
    """Encode a server-to-client text frame (never masked)."""
    data = payload.encode() if isinstance(payload, str) else payload
    header = bytearray([0x80 | opcode])
    length = len(data)
    if length < 126:
        header.append(length)
    elif length < 65536:
        header.append(126)
        header.extend(struct.pack(">H", length))
    else:
        header.append(127)
        header.extend(struct.pack(">Q", length))
    return bytes(header) + data


def decode_frame(buffer):
    """Decode one client frame from the front of ``buffer`` (bytes).

    Returns ``(opcode, payload_bytes, bytes_consumed)`` or ``None`` when
    the buffer does not hold a complete frame yet. Handles masked
    client frames and 16/64-bit lengths.
    """
    if len(buffer) < 2:
        return None
    first, second = buffer[0], buffer[1]
    opcode = first & 0x0F
    masked = second & 0x80
    length = second & 0x7F
    offset = 2
    if length == 126:
        if len(buffer) < 4:
            return None
        length = struct.unpack(">H", buffer[2:4])[0]
        offset = 4
    elif length == 127:
        if len(buffer) < 10:
            return None
        length = struct.unpack(">Q", buffer[2:10])[0]
        offset = 10
    mask = None
    if masked:
        if len(buffer) < offset + 4:
            return None
        mask = buffer[offset:offset + 4]
        offset += 4
    if len(buffer) < offset + length:
        return None
    payload = bytearray(buffer[offset:offset + length])
    if mask:
        for i in range(len(payload)):
            payload[i] ^= mask[i % 4]
    return opcode, bytes(payload), offset + length


class DeviceChannelServer:
    """WebSocket server for one device-to-service channel per connection.

    Devices send JSON frames: ``{"type": "hello", "device_id": ...}``,
    ``{"type": "telemetry", "samples": [...]}``, ``{"type": "log", ...}``.
    The server answers ``welcome`` frames, stores telemetry/logs, and
    pushes queued commands. Heartbeat pings keep the channel alive and
    surface dead connections.
    """

    def __init__(self, store, host="127.0.0.1", port=0, heartbeat_seconds=30):
        self.store = store
        self.host = host
        self.port = port
        self.heartbeat_seconds = heartbeat_seconds
        self._sock = None
        self._thread = None
        self._stop = threading.Event()
        self.received = []  # (device_id, message) log for tests/diagnostics
        self._outboxes = {}  # device_id -> list of payloads to push
        self._outbox_lock = threading.Lock()

    @property
    def actual_port(self):
        return self._sock.getsockname()[1] if self._sock else None

    def push_command(self, device_id, payload):
        """Queue a payload to be pushed to a connected device."""
        with self._outbox_lock:
            self._outboxes.setdefault(device_id, []).append(payload)

    def start(self):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind((self.host, self.port))
        self._sock.listen(16)
        self._sock.settimeout(0.5)
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        if self._sock:
            self._sock.close()
        if self._thread:
            self._thread.join(timeout=2)

    def _serve(self):
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn):
        conn.settimeout(self.heartbeat_seconds)
        device_id = None
        try:
            request = b""
            while b"\r\n\r\n" not in request:
                chunk = conn.recv(4096)
                if not chunk:
                    return
                request += chunk
            headers = {}
            for line in request.decode(errors="replace").split("\r\n")[1:]:
                if ": " in line:
                    key, value = line.split(": ", 1)
                    headers[key.lower()] = value.strip()
            key = headers.get("sec-websocket-key")
            if not key:
                conn.close()
                return
            response = (
                "HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                "Sec-WebSocket-Accept: %s\r\n\r\n" % websocket_accept_key(key)
            )
            conn.sendall(response.encode())
            buffer = b""
            last_ping = time.time()
            while not self._stop.is_set():
                if time.time() - last_ping >= self.heartbeat_seconds:
                    conn.sendall(encode_text_frame('{"type": "ping"}', opcode=0x9))
                    last_ping = time.time()
                try:
                    chunk = conn.recv(4096)
                except socket.timeout:
                    continue
                if not chunk:
                    break
                buffer += chunk
                while True:
                    frame = decode_frame(buffer)
                    if frame is None:
                        break
                    opcode, payload, consumed = frame
                    buffer = buffer[consumed:]
                    if opcode == 0x8:  # close
                        return
                    if opcode == 0x9:  # ping -> pong
                        conn.sendall(encode_text_frame(payload.decode(errors="replace"), opcode=0xA))
                        continue
                    if opcode != 0x1:
                        continue
                    message = json.loads(payload.decode())
                    device_id = self._on_message(conn, device_id, message)
                    # Push anything queued for this device.
                    if device_id:
                        with self._outbox_lock:
                            queued = self._outboxes.pop(device_id, [])
                        for item in queued:
                            conn.sendall(encode_text_frame(json.dumps(item)))
        except (OSError, ValueError, json.JSONDecodeError):
            return
        finally:
            conn.close()

    def _on_message(self, conn, device_id, message):
        msg_type = message.get("type")
        if msg_type == "hello":
            device_id = message.get("device_id")
            self.store.register_device(device_id, message.get("model", "unknown"),
                                       message.get("site"))
            conn.sendall(encode_text_frame(json.dumps(
                {"type": "welcome", "device_id": device_id})))
        elif msg_type == "telemetry" and device_id:
            samples = message.get("samples", [])
            self.store.ingest_telemetry(device_id, samples,
                                        message.get("idempotency_key"))
            conn.sendall(encode_text_frame(json.dumps(
                {"type": "ack", "samples": len(samples)})))
        elif msg_type == "log" and device_id:
            self.store.ingest_logs(device_id, [message.get("entry", {})])
        if device_id:
            self.received.append((device_id, message))
        return device_id
