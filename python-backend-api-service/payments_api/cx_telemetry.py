"""Customer-experience infrastructure telemetry and lifecycle insights.

Added Dec 10, 2026 for the Cisco Backend Software Engineer role
(req 2031267, CX Engineering / Cisco IQ): core microservice shape for
monitoring infrastructure health, automating operational workflows, and
surfacing predictive lifecycle insights from device telemetry streams.

The store mirrors the PostgreSQL schema in ``schema_cx.sql`` (devices,
telemetry_samples, automation_actions) so the same rows map 1:1 onto
relational tables; this module keeps them in thread-safe in-memory
dicts, matching the rest of the service.
"""

from __future__ import annotations

import itertools
import re
import threading
from datetime import date

from .models import ValidationError

_DEVICE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")
_VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
_HOSTNAME = re.compile(r"(?m)^\s*hostname[:\s]+([A-Za-z0-9_-]+)\s*$")
_CONFIG_FORMATS = {"json", "yaml"}


def _version_tuple(version: str) -> tuple[int, int, int]:
    match = _VERSION.match(version or "")
    if not match:
        raise ValidationError("software_version must look like 17.9.4")
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


def _parse_date(value, field: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{field} must be a YYYY-MM-DD date")


def validate_device(body: dict) -> dict:
    device_id = body.get("device_id")
    if not isinstance(device_id, str) or not _DEVICE_ID.match(device_id):
        raise ValidationError("device_id must be 3-64 chars of letters, digits, - or _")
    for field in ("model", "site"):
        if not isinstance(body.get(field), str) or not body[field].strip():
            raise ValidationError(f"{field} is required")
    _version_tuple(body.get("software_version", ""))
    recommended = body.get("recommended_version") or body["software_version"]
    _version_tuple(recommended)
    lifecycle_end = _parse_date(body.get("lifecycle_end_date"), "lifecycle_end_date")
    return {
        "device_id": device_id,
        "model": body["model"].strip(),
        "site": body["site"].strip(),
        "software_version": body["software_version"],
        "recommended_version": recommended,
        "lifecycle_end_date": lifecycle_end.isoformat(),
    }


def validate_telemetry(body: dict) -> dict:
    cleaned = {}
    for field in ("cpu_pct", "memory_pct"):
        value = body.get(field)
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValidationError(f"{field} must be a number")
        if not 0 <= value <= 100:
            raise ValidationError(f"{field} must be between 0 and 100")
        cleaned[field] = float(value)
    for field in ("interface_errors", "latency_ms"):
        value = body.get(field)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValidationError(f"{field} must be a non-negative integer")
        cleaned[field] = value
    config_format = body.get("config_format", "json")
    if config_format not in _CONFIG_FORMATS:
        raise ValidationError("config_format must be json or yaml")
    cleaned["config_format"] = config_format
    config_text = body.get("config_text", "")
    if not isinstance(config_text, str):
        raise ValidationError("config_text must be a string")
    match = _HOSTNAME.search(config_text)
    cleaned["hostname"] = match.group(1) if match else None
    return cleaned


class CxStore:
    """Thread-safe device registry, telemetry samples, automation actions."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._devices: dict[str, dict] = {}
        self._samples: dict[str, list[dict]] = {}
        self._actions: list[dict] = []
        self._action_keys: set[tuple[str, str]] = set()
        self._counter = itertools.count(1)

    def register_device(self, cleaned: dict) -> dict:
        with self._lock:
            if cleaned["device_id"] in self._devices:
                raise ValidationError("device_id already registered")
            self._devices[cleaned["device_id"]] = dict(cleaned)
            self._samples[cleaned["device_id"]] = []
            return dict(cleaned)

    def get_device(self, device_id: str) -> dict | None:
        with self._lock:
            device = self._devices.get(device_id)
            return dict(device) if device else None

    def ingest_telemetry(self, device_id: str, cleaned: dict) -> dict:
        with self._lock:
            if device_id not in self._devices:
                raise ValidationError("device not found")
            sample = {"sample_id": next(self._counter), "device_id": device_id, **cleaned}
            self._samples[device_id].append(sample)
            return dict(sample)

    def _queue_action(self, device_id: str, action: str, reason: str) -> None:
        key = (device_id, action)
        if key in self._action_keys:
            return
        self._action_keys.add(key)
        self._actions.append(
            {"device_id": device_id, "action": action, "reason": reason, "status": "queued"}
        )

    def insights(self, device_id: str, today: date | None = None) -> dict | None:
        today = today or date.today()
        with self._lock:
            device = self._devices.get(device_id)
            if device is None:
                return None
            samples = list(self._samples[device_id])
            score = 100
            findings: list[str] = []
            if samples:
                latest = samples[-1]
                if latest["cpu_pct"] >= 90:
                    score -= 30
                    findings.append("cpu_saturated")
                elif latest["cpu_pct"] >= 75:
                    score -= 15
                    findings.append("cpu_high")
                if latest["memory_pct"] >= 90:
                    score -= 25
                    findings.append("memory_pressure")
                if latest["interface_errors"] >= 100:
                    score -= 25
                    findings.append("interface_errors_high")
                elif latest["interface_errors"] > 0:
                    score -= 10
                    findings.append("interface_errors_present")
                if latest["latency_ms"] >= 200:
                    score -= 20
                    findings.append("latency_high")
            score = max(score, 0)
            status = "healthy" if score >= 85 else "degraded" if score >= 60 else "critical"
            days_to_eol = (_parse_date(device["lifecycle_end_date"], "lifecycle_end_date") - today).days
            upgrade_available = _version_tuple(device["software_version"]) < _version_tuple(
                device["recommended_version"]
            )
            if status == "critical":
                self._queue_action(device_id, "open_support_case", "health score critical")
            if upgrade_available:
                self._queue_action(
                    device_id, "schedule_upgrade", f"recommended {device['recommended_version']}"
                )
            if days_to_eol < 180:
                self._queue_action(device_id, "plan_refresh", f"lifecycle ends in {days_to_eol} days")
            actions = [dict(a) for a in self._actions if a["device_id"] == device_id]
            return {
                "device_id": device_id,
                "health_score": score,
                "status": status,
                "findings": findings,
                "samples": len(samples),
                "days_to_lifecycle_end": days_to_eol,
                "upgrade_available": upgrade_available,
                "recommended_version": device["recommended_version"],
                "automation_actions": actions,
            }

    def fleet_summary(self, today: date | None = None) -> dict:
        with self._lock:
            device_ids = list(self._devices)
        counts = {"healthy": 0, "degraded": 0, "critical": 0}
        for device_id in device_ids:
            insight = self.insights(device_id, today=today)
            if insight:
                counts[insight["status"]] += 1
        return {"devices": len(device_ids), **counts}
