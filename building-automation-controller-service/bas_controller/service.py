"""Service layer: the full-stack API surface of the BAS controller service.

`BASService` ties zones, telemetry and alarms together the way the real
service does: register controllers, ingest readings, run a control cycle
across every zone, and serve zone status, alarms and a daily report. The
functions here are the same shape as the REST endpoints a Java/Spring
front end would call (GET /zones/{id}, POST /readings, GET /alarms).
"""

from __future__ import annotations

from .alarms import run_alarm_checks
from .controllers import ZoneController, load_zones
from .telemetry import Reading, TelemetryStore


class BASService:
    def __init__(self, zones_path: str, db_path: str = ":memory:"):
        self.zones: dict[str, ZoneController] = load_zones(zones_path)
        self.store = TelemetryStore(db_path)
        self.alarm_history: list[dict] = []

    def register_zone(self, zone: ZoneController) -> None:
        self.zones[zone.zone_id] = zone

    def ingest_reading(self, reading: Reading) -> dict:
        """Ingest one reading, run the control cycle and the alarm checks."""
        stored, problems = self.store.ingest(reading)
        if not stored:
            return {"stored": False, "problems": problems}
        zone = self.zones.get(reading.zone_id)
        if zone is None:
            return {"stored": True, "problems": ["unknown zone; no control cycle run"]}
        command = zone.control_cycle(reading.temp_c)
        recent = [r["temp_c"] for r in
                  self.store.readings_for_zone(reading.zone_id, limit=6)][::-1]
        alarms = run_alarm_checks(zone, reading, recent)
        self.alarm_history.extend(a.as_dict() for a in alarms)
        return {"stored": True, "command": command,
                "alarms": [a.as_dict() for a in alarms]}

    def zone_status(self, zone_id: str) -> dict | None:
        """Current status of one zone for the operator dashboard."""
        zone = self.zones.get(zone_id)
        if zone is None:
            return None
        latest = self.store.latest.get(zone_id)
        return {
            "zone_id": zone.zone_id,
            "name": zone.name,
            "setpoint_c": zone.effective_setpoint(),
            "occupied": zone.occupied,
            "heating": zone.heating,
            "cooling": zone.cooling,
            "damper_pct": zone.damper_pct,
            "firmware_version": zone.firmware_version,
            "latest_temp_c": latest.temp_c if latest else None,
            "latest_co2_ppm": latest.co2_ppm if latest else None,
        }

    def open_alarms(self, severity: str | None = None) -> list[dict]:
        if severity is None:
            return list(self.alarm_history)
        return [a for a in self.alarm_history if a["severity"] == severity]

    def daily_report(self) -> dict:
        """Plain-text-ready daily roll-up for the facilities team."""
        zones_reporting = len(self.store.latest)
        critical = len(self.open_alarms("critical"))
        warning = len(self.open_alarms("warning"))
        return {
            "zones_configured": len(self.zones),
            "zones_reporting": zones_reporting,
            "readings_stored": self.store.count(),
            "critical_alarms": critical,
            "warning_alarms": warning,
            "alarms": self.alarm_history,
        }
