"""Simulated embedded device: register map, USB endpoints, OTA updates,
watchdog.

A Python model of the device-side behaviour an embedded Linux role
works with — the kind of device a Verkada camera is: sensors behind an
I2C-style register map, a USB interface for provisioning/debug, firmware
delivered over the air, and a hardware watchdog that resets the device
if the main loop stalls.

Honest scope: this is a *model* of those interfaces, not real hardware
access. There is no I2C bus, no USB stack, no real flash, and no kernel
driver here: registers are a dict, USB transfers are validated calls,
and the OTA image is a byte string whose checksum is verified before
the version flips. All sensor readings are synthetic and seeded.
Embedded Linux, Yocto, kernel patches and real device drivers are gaps
on the author's record and are not claimed here.
"""

from __future__ import annotations

import random
import zlib
from dataclasses import dataclass, field
from enum import Enum


# ---------------------------------------------------------------------------
# I2C-style register map
# ---------------------------------------------------------------------------

class RegisterError(ValueError):
    """Raised for an invalid register address, value, or access."""


@dataclass
class RegisterMap:
    """Byte-wide registers addressed like an I2C sensor.

    `readonly` holds addresses the firmware may read but never write
    (device id, silicon revision). Every access is appended to
    `transactions` so a test can prove exactly what the driver did.
    """

    registers: dict[int, int] = field(default_factory=dict)
    readonly: frozenset[int] = frozenset({0x00, 0x01})  # DEVICE_ID, REVISION

    def __post_init__(self) -> None:
        self.transactions: list[tuple[str, int, int, bool]] = []
        for addr, value in self.registers.items():
            self._check_addr(addr)
            self._check_value(value)

    @staticmethod
    def _check_addr(addr: int) -> None:
        if not isinstance(addr, int) or not 0x00 <= addr <= 0xFF:
            raise RegisterError(f"register address out of range: {addr!r}")

    @staticmethod
    def _check_value(value: int) -> None:
        if not isinstance(value, int) or not 0x00 <= value <= 0xFF:
            raise RegisterError(f"register value out of range: {value!r}")

    def read(self, addr: int) -> int:
        """Read one register; unknown addresses read as 0x00."""
        self._check_addr(addr)
        value = self.registers.get(addr, 0x00)
        self.transactions.append(("read", addr, value, True))
        return value

    def write(self, addr: int, value: int) -> None:
        """Write one register; read-only and out-of-range writes fail."""
        self._check_addr(addr)
        self._check_value(value)
        if addr in self.readonly:
            self.transactions.append(("write", addr, value, False))
            raise RegisterError(f"register 0x{addr:02X} is read-only")
        self.registers[addr] = value
        self.transactions.append(("write", addr, value, True))

    def read_block(self, start: int, count: int) -> list[int]:
        """Read `count` consecutive registers starting at `start`."""
        if count < 0:
            raise RegisterError(f"negative block length: {count}")
        return [self.read(start + i) for i in range(count)]


# ---------------------------------------------------------------------------
# USB endpoints
# ---------------------------------------------------------------------------

class UsbError(ValueError):
    """Raised for an invalid endpoint, direction, or transfer."""


class TransferType(str, Enum):
    CONTROL = "control"
    BULK = "bulk"
    INTERRUPT = "interrupt"


class Direction(str, Enum):
    IN = "in"    # device -> host
    OUT = "out"  # host -> device


@dataclass(frozen=True)
class UsbEndpoint:
    """One USB endpoint descriptor."""

    address: int          # 1-15
    direction: Direction
    transfer_type: TransferType
    max_packet_size: int  # bytes

    def __post_init__(self) -> None:
        if not 1 <= self.address <= 15:
            raise UsbError(f"endpoint address out of range: {self.address}")
        if self.max_packet_size <= 0 or self.max_packet_size > 1024:
            raise UsbError(f"bad max packet size: {self.max_packet_size}")


@dataclass
class UsbDevice:
    """A USB device with an endpoint set and an attach state.

    Transfers are validated against the endpoint table: a transfer to
    an unenumerated endpoint, in the wrong direction, or larger than
    the endpoint's max packet size is rejected, never silently
    truncated.
    """

    vendor_id: int
    product_id: int
    endpoints: list[UsbEndpoint] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.attached: bool = False
        self.transfers: list[tuple[int, Direction, int, bool]] = []
        seen = set()
        for ep in self.endpoints:
            key = (ep.address, ep.direction)
            if key in seen:
                raise UsbError(f"duplicate endpoint {key}")
            seen.add(key)

    def attach(self) -> None:
        self.attached = True

    def detach(self) -> None:
        self.attached = False

    def enumerate(self) -> list[UsbEndpoint]:
        """Return the endpoint descriptors the host sees on attach."""
        if not self.attached:
            raise UsbError("device not attached; nothing to enumerate")
        return list(self.endpoints)

    def transfer(self, address: int, direction: Direction,
                 data: bytes) -> int:
        """Send/receive `data` on one endpoint; returns bytes moved."""
        if not self.attached:
            raise UsbError("device not attached")
        ep = next((e for e in self.endpoints
                   if e.address == address and e.direction == direction),
                  None)
        if ep is None:
            self.transfers.append((address, direction, len(data), False))
            raise UsbError(f"no {direction.value} endpoint {address}")
        if len(data) > ep.max_packet_size:
            self.transfers.append((address, direction, len(data), False))
            raise UsbError(
                f"{len(data)} bytes exceeds max packet "
                f"{ep.max_packet_size} on endpoint {address}")
        self.transfers.append((address, direction, len(data), True))
        return len(data)


# ---------------------------------------------------------------------------
# OTA firmware update
# ---------------------------------------------------------------------------

class OtaState(str, Enum):
    IDLE = "idle"
    DOWNLOADING = "downloading"
    VERIFYING = "verifying"
    STAGED = "staged"
    APPLYING = "applying"
    DONE = "done"
    FAILED = "failed"


class OtaError(ValueError):
    """Raised when an OTA step is called in the wrong state."""


@dataclass
class OtaUpdate:
    """Firmware delivered over the air, verified before it is applied.

    The image is downloaded in chunks, its CRC-32 is checked against
    the expected value, and only then is the version flipped. A failed
    verify or a failed apply leaves the device on its previous
    version (rollback): a bad image never becomes the running image.
    """

    current_version: str
    expected_crc32: int

    def __post_init__(self) -> None:
        self.state: OtaState = OtaState.IDLE
        self.chunks: list[bytes] = []
        self.applied_version: str | None = None

    def start(self) -> None:
        if self.state is not OtaState.IDLE:
            raise OtaError(f"cannot start OTA from {self.state.value}")
        self.state = OtaState.DOWNLOADING

    def download_chunk(self, chunk: bytes) -> None:
        if self.state is not OtaState.DOWNLOADING:
            raise OtaError(f"cannot download in {self.state.value}")
        self.chunks.append(chunk)

    def verify(self) -> bool:
        """Check the downloaded image; True stages it, False fails it."""
        if self.state is not OtaState.DOWNLOADING:
            raise OtaError(f"cannot verify in {self.state.value}")
        self.state = OtaState.VERIFYING
        image = b"".join(self.chunks)
        ok = zlib.crc32(image) == self.expected_crc32
        self.state = OtaState.STAGED if ok else OtaState.FAILED
        return ok

    def apply(self, new_version: str) -> str:
        """Flip the running version; only a staged image can apply."""
        if self.state is not OtaState.STAGED:
            raise OtaError(f"cannot apply in {self.state.value}")
        self.state = OtaState.APPLYING
        self.current_version = new_version
        self.applied_version = new_version
        self.state = OtaState.DONE
        return self.current_version

    def rollback_version(self) -> str:
        """Version the device is actually running after a failure."""
        return self.current_version


# ---------------------------------------------------------------------------
# Watchdog
# ---------------------------------------------------------------------------

@dataclass
class Watchdog:
    """Hardware watchdog: the main loop must pet it on schedule.

    `check(now)` returns True while the device is healthy and False
    once the loop has been silent longer than `timeout_s` — the point
    at which real hardware would reset the device.
    """

    timeout_s: float
    last_pet_s: float = 0.0

    def pet(self, now: float) -> None:
        self.last_pet_s = now

    def expired(self, now: float) -> bool:
        return (now - self.last_pet_s) > self.timeout_s


# ---------------------------------------------------------------------------
# The device itself
# ---------------------------------------------------------------------------

@dataclass
class DeviceEvent:
    """One event the device emits (health, sensor, or fault)."""

    device_id: str
    kind: str  # "temperature", "motion", "watchdog_reset", "ota_done"
    timestamp: float
    detail: str


@dataclass
class EmbeddedDevice:
    """A simulated camera-class embedded device.

    Combines a register map (sensor config/status), a USB interface,
    an OTA updater and a watchdog into one object the pipeline can
    drive: `tick()` advances simulated time, samples the temperature
    sensor, and trips a watchdog reset if the loop stalls.
    """

    device_id: str
    registers: RegisterMap = field(default_factory=lambda: RegisterMap(
        {0x00: 0x5A, 0x01: 0x02, 0x10: 0x00, 0x11: 0x00}))
    usb: UsbDevice = field(default_factory=lambda: UsbDevice(
        vendor_id=0x1234, product_id=0x0001, endpoints=[
            UsbEndpoint(1, Direction.IN, TransferType.BULK, 512),
            UsbEndpoint(2, Direction.OUT, TransferType.BULK, 512),
            UsbEndpoint(3, Direction.IN, TransferType.INTERRUPT, 64),
        ]))
    watchdog: Watchdog = field(default_factory=lambda: Watchdog(5.0))

    def __post_init__(self) -> None:
        self.time_s: float = 0.0
        self.events: list[DeviceEvent] = []
        self.resets: int = 0

    def sample_temperature(self, seed: int = 7) -> float:
        """Seeded synthetic temperature reading in Celsius (20-35 C)."""
        rng = random.Random(seed + int(self.time_s * 10))
        temp = round(rng.uniform(20.0, 35.0), 2)
        self.registers.write(0x10, int(temp) & 0xFF)
        return temp

    def tick(self, dt_s: float = 1.0, seed: int = 7,
             pet_watchdog: bool = True) -> list[DeviceEvent]:
        """Advance simulated time by `dt_s`; sample + watchdog check.

        Returns the events produced on this tick (possibly empty).
        A healthy loop pets the watchdog every tick; pass
        `pet_watchdog=False` to model a stalled loop — once the loop
        has been silent longer than the timeout, a `watchdog_reset`
        event is emitted, a reset is counted, and the watchdog is
        re-pet as the reset would.
        """
        self.time_s += dt_s
        if pet_watchdog:
            self.watchdog.pet(self.time_s)
        produced: list[DeviceEvent] = []
        temp = self.sample_temperature(seed=seed)
        produced.append(DeviceEvent(
            self.device_id, "temperature", self.time_s,
            f"temperature {temp} C"))
        if self.watchdog.expired(self.time_s):
            self.resets += 1
            self.watchdog.pet(self.time_s)
            produced.append(DeviceEvent(
                self.device_id, "watchdog_reset", self.time_s,
                f"watchdog expired after {self.watchdog.timeout_s}s; "
                f"device reset #{self.resets}"))
        self.events.extend(produced)
        return produced

    def health_report(self) -> dict:
        """One-line health summary: version, resets, register traffic."""
        return {
            "device_id": self.device_id,
            "uptime_s": self.time_s,
            "resets": self.resets,
            "register_transactions": len(self.registers.transactions),
            "usb_transfers": len(self.usb.transfers),
            "events": len(self.events),
        }
