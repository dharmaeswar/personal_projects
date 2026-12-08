"""Device model: NVMe Identify Controller data and SMART / Health log.

The host tool never talks to real hardware in this project. A drive is
described by a JSON fixture in the shape of an NVMe Identify Controller
structure plus a SMART / Health Information log page, and this module
parses and validates that fixture so the checks, reports and release
gate all work on typed data instead of raw dicts.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class IdentifyController:
    model_number: str
    serial_number: str
    firmware_revision: str
    capacity_bytes: int
    namespaces: int
    pci_vendor_id: str
    pci_subsystem_vendor_id: str
    controller_type: str  # "Client" or "Enterprise"


@dataclass
class SmartHealthLog:
    temperature_kelvin: int
    percentage_used: int
    media_errors: int
    power_on_hours: int
    power_cycles: int
    unsafe_shutdowns: int
    data_units_read: int
    data_units_written: int
    host_read_commands: int
    host_write_commands: int
    critical_warning: int = 0
    available_spare_percent: int = 100
    available_spare_threshold_percent: int = 10


@dataclass
class Device:
    identify: IdentifyController
    health: SmartHealthLog
    # OCP Datacenter NVMe SSD Specification fields (2.x), when present.
    ocp_smart: dict = field(default_factory=dict)
    source_path: str = ""

    @property
    def temperature_celsius(self) -> int:
        return self.health.temperature_kelvin - 273

    @property
    def model(self) -> str:
        return self.identify.model_number

    @property
    def is_enterprise(self) -> bool:
        return self.identify.controller_type == "Enterprise"


class DeviceLoadError(ValueError):
    """Raised when a device fixture is missing fields or has bad values."""


def load_device(path: str | Path) -> Device:
    """Load and validate a device fixture from a JSON file."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise DeviceLoadError(f"cannot read device fixture {path}: {exc}") from exc
    return parse_device(raw, source_path=str(path))


def parse_device(raw: dict, source_path: str = "") -> Device:
    if not isinstance(raw, dict):
        raise DeviceLoadError("device fixture must be a JSON object")
    ident = raw.get("identify")
    health = raw.get("health")
    if not isinstance(ident, dict) or not isinstance(health, dict):
        raise DeviceLoadError("device fixture needs 'identify' and 'health' objects")
    for key in ("model_number", "serial_number", "firmware_revision"):
        if not ident.get(key):
            raise DeviceLoadError(f"identify.{key} is missing or empty")
    capacity = ident.get("capacity_bytes")
    if not isinstance(capacity, int) or capacity <= 0:
        raise DeviceLoadError("identify.capacity_bytes must be a positive integer")
    namespaces = ident.get("namespaces", 1)
    if not isinstance(namespaces, int) or namespaces < 1:
        raise DeviceLoadError("identify.namespaces must be a positive integer")
    for key in ("temperature_kelvin", "percentage_used", "media_errors",
                "power_on_hours", "power_cycles", "unsafe_shutdowns",
                "data_units_read", "data_units_written",
                "host_read_commands", "host_write_commands"):
        value = health.get(key)
        if not isinstance(value, int) or value < 0:
            raise DeviceLoadError(f"health.{key} must be a non-negative integer")
    if not 0 <= health["percentage_used"] <= 255:
        raise DeviceLoadError("health.percentage_used must be 0-255")
    if not 200 <= health["temperature_kelvin"] <= 400:
        raise DeviceLoadError("health.temperature_kelvin must be 200-400 K")
    ocp = raw.get("ocp_smart", {})
    if not isinstance(ocp, dict):
        raise DeviceLoadError("ocp_smart must be an object when present")
    return Device(
        identify=IdentifyController(
            model_number=ident["model_number"],
            serial_number=ident["serial_number"],
            firmware_revision=ident["firmware_revision"],
            capacity_bytes=capacity,
            namespaces=namespaces,
            pci_vendor_id=ident.get("pci_vendor_id", ""),
            pci_subsystem_vendor_id=ident.get("pci_subsystem_vendor_id", ""),
            controller_type=ident.get("controller_type", "Client"),
        ),
        health=SmartHealthLog(
            temperature_kelvin=health["temperature_kelvin"],
            percentage_used=health["percentage_used"],
            media_errors=health["media_errors"],
            power_on_hours=health["power_on_hours"],
            power_cycles=health["power_cycles"],
            unsafe_shutdowns=health["unsafe_shutdowns"],
            data_units_read=health["data_units_read"],
            data_units_written=health["data_units_written"],
            host_read_commands=health["host_read_commands"],
            host_write_commands=health["host_write_commands"],
            critical_warning=health.get("critical_warning", 0),
            available_spare_percent=health.get("available_spare_percent", 100),
            available_spare_threshold_percent=health.get(
                "available_spare_threshold_percent", 10),
        ),
        ocp_smart=ocp,
        source_path=source_path,
    )
