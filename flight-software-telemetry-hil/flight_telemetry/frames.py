"""Telemetry frame: encoding, CRC-16 (CCITT-FALSE) and decoding.

A flight computer emits one fixed-rate frame per tick. A frame carries a
sequence number, a tick timestamp, the flight mode, a small set of sensor
channels, and a CRC over the payload so the ground station can tell a
corrupted frame from a good one. This module is pure and deterministic:
no I/O, no randomness, no wall clock.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass, field

# Channel names and their valid ranges (engineering units). Limits are
# checked by the ground station, not by this module.
CHANNEL_LIMITS = {
    "accel_x_g": (-12.0, 12.0),
    "accel_y_g": (-12.0, 12.0),
    "accel_z_g": (-12.0, 12.0),
    "gyro_x_dps": (-500.0, 500.0),
    "tank_pressure_psi": (0.0, 4500.0),
    "temp_c": (-60.0, 120.0),
    "valve_open": (0.0, 1.0),
}

CHANNELS = tuple(CHANNEL_LIMITS)

MODES = ("PRELAUNCH", "ASCENT", "COAST", "DESCENT")


def crc16_ccitt(data: bytes, init: int = 0xFFFF) -> int:
    """CRC-16/CCITT-FALSE: poly 0x1021, init 0xFFFF, no reflection."""
    crc = init
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


@dataclass
class TelemetryFrame:
    seq: int
    tick_ms: int
    mode: str
    channels: dict = field(default_factory=dict)
    crc: int = 0

    def payload_bytes(self) -> bytes:
        """Canonical bytes covered by the CRC: seq, tick, mode, channels."""
        ordered = {name: self.channels.get(name, 0.0) for name in CHANNELS}
        body = json.dumps(
            {"seq": self.seq, "tick_ms": self.tick_ms, "mode": self.mode,
             "channels": ordered},
            sort_keys=True, separators=(",", ":"),
        ).encode("utf-8")
        return body

    def seal(self) -> "TelemetryFrame":
        """Compute and store the CRC for this frame. Returns self."""
        self.crc = crc16_ccitt(self.payload_bytes())
        return self

    def encode(self) -> bytes:
        """Wire form: 2-byte CRC prefix + payload."""
        self.seal()
        return struct.pack(">H", self.crc) + self.payload_bytes()

    @classmethod
    def decode(cls, raw: bytes) -> "TelemetryFrame":
        """Decode wire bytes. Raises ValueError on CRC mismatch or bad shape."""
        if len(raw) < 3:
            raise ValueError("frame too short: %d bytes" % len(raw))
        (crc,) = struct.unpack(">H", raw[:2])
        body = json.loads(raw[2:].decode("utf-8"))
        frame = cls(
            seq=int(body["seq"]),
            tick_ms=int(body["tick_ms"]),
            mode=str(body["mode"]),
            channels={k: float(v) for k, v in body["channels"].items()},
            crc=crc,
        )
        if frame.mode not in MODES:
            raise ValueError("unknown mode: %r" % frame.mode)
        if crc16_ccitt(frame.payload_bytes()) != crc:
            raise ValueError("CRC mismatch on seq %d" % frame.seq)
        return frame

    def channel(self, name: str) -> float:
        if name not in CHANNEL_LIMITS:
            raise KeyError("unknown channel: %r" % name)
        return float(self.channels.get(name, 0.0))
