"""Network device inventory + health service (Cisco SWE I 2023935 update).

Backend module: register devices (router/switch/access point), record
heartbeat health samples, and summarize fleet health by site. Pure stdlib,
in-memory store, validation mirrors the REST layer's error style.
"""
from __future__ import annotations

import ipaddress
import itertools
import threading

DEVICE_TYPES = {"router", "switch", "access_point", "firewall"}
STATUSES = {"online", "degraded", "offline"}


class DeviceValidationError(ValueError):
    pass


def validate_device(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise DeviceValidationError("payload must be an object")
    name = str(payload.get("name", "")).strip()
    dtype = str(payload.get("device_type", "")).strip().lower()
    site = str(payload.get("site", "")).strip()
    ip = str(payload.get("management_ip", "")).strip()
    if not name:
        raise DeviceValidationError("name is required")
    if dtype not in DEVICE_TYPES:
        raise DeviceValidationError(f"device_type must be one of {sorted(DEVICE_TYPES)}")
    if not site:
        raise DeviceValidationError("site is required")
    try:
        ipaddress.ip_address(ip)
    except ValueError:
        raise DeviceValidationError("management_ip must be a valid IP address") from None
    return {"name": name, "device_type": dtype, "site": site, "management_ip": ip}


def validate_heartbeat(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise DeviceValidationError("payload must be an object")
    status = str(payload.get("status", "")).strip().lower()
    if status not in STATUSES:
        raise DeviceValidationError(f"status must be one of {sorted(STATUSES)}")
    cpu = payload.get("cpu_percent")
    if cpu is not None and not (isinstance(cpu, (int, float)) and 0 <= cpu <= 100):
        raise DeviceValidationError("cpu_percent must be between 0 and 100")
    return {"status": status, "cpu_percent": cpu}


class DeviceStore:
    """Thread-safe in-memory device registry with heartbeat history."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._devices: dict[str, dict] = {}
        self._counter = itertools.count(1)

    def register(self, cleaned: dict) -> dict:
        with self._lock:
            for d in self._devices.values():
                if d["management_ip"] == cleaned["management_ip"]:
                    raise DeviceValidationError("management_ip already registered")
            device_id = f"dev_{next(self._counter):06d}"
            device = {"id": device_id, **cleaned, "status": "offline", "heartbeats": []}
            self._devices[device_id] = device
            return self._public(device)

    def heartbeat(self, device_id: str, cleaned: dict) -> dict | None:
        with self._lock:
            device = self._devices.get(device_id)
            if device is None:
                return None
            device["status"] = cleaned["status"]
            device["heartbeats"].append(cleaned)
            return self._public(device)

    def get(self, device_id: str) -> dict | None:
        with self._lock:
            device = self._devices.get(device_id)
            return self._public(device) if device else None

    def fleet_summary(self) -> dict:
        with self._lock:
            by_status = {s: 0 for s in sorted(STATUSES)}
            by_site: dict[str, int] = {}
            for d in self._devices.values():
                by_status[d["status"]] += 1
                by_site[d["site"]] = by_site.get(d["site"], 0) + 1
            total = len(self._devices)
            return {
                "total_devices": total,
                "by_status": by_status,
                "by_site": by_site,
                "online_rate": round(by_status["online"] / total, 4) if total else 0.0,
            }

    @staticmethod
    def _public(device: dict) -> dict:
        return {k: v for k, v in device.items() if k != "heartbeats"} | {
            "heartbeat_count": len(device["heartbeats"])
        }
