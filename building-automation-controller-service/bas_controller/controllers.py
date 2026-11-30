"""Zone controllers for a building automation system (BAS).

A controller owns one HVAC zone: it holds a temperature setpoint schedule,
reads the zone sensor, and computes heating / cooling / damper commands each
control cycle. The loop is deliberately simple and testable: a deadband
around the setpoint, occupancy modes that shift the setpoint, and a damper
command proportional to the temperature error.
"""

from __future__ import annotations

from dataclasses import dataclass, field

MIN_SETPOINT_C = 16.0
MAX_SETPOINT_C = 28.0
DEADBAND_C = 0.5
MAX_DAMPER_PCT = 100.0


@dataclass
class ZoneController:
    """One BAS zone controller (heating, cooling, damper)."""

    zone_id: str
    name: str
    setpoint_c: float = 22.0
    occupied: bool = True
    heating: bool = False
    cooling: bool = False
    damper_pct: float = 0.0
    firmware_version: str = "1.4.2"
    last_command: dict = field(default_factory=dict)

    def set_setpoint(self, value_c: float) -> None:
        """Set the zone setpoint; out-of-range values are rejected."""
        if not MIN_SETPOINT_C <= value_c <= MAX_SETPOINT_C:
            raise ValueError(
                f"setpoint {value_c} outside {MIN_SETPOINT_C}-{MAX_SETPOINT_C} C"
            )
        self.setpoint_c = value_c

    def effective_setpoint(self) -> float:
        """Occupied setpoint, or a 3 C setback when the zone is unoccupied."""
        return self.setpoint_c if self.occupied else self.setpoint_c + 3.0

    def control_cycle(self, measured_temp_c: float) -> dict:
        """One control cycle: decide heating/cooling/damper from a reading.

        Returns the command dict sent to the controller hardware and records
        it as the last command (used by damper-response fault detection).
        """
        target = self.effective_setpoint()
        error = measured_temp_c - target
        self.heating = error < -DEADBAND_C
        self.cooling = error > DEADBAND_C
        if self.heating or self.cooling:
            self.damper_pct = min(MAX_DAMPER_PCT, round(abs(error) * 20.0, 1))
        else:
            self.damper_pct = 0.0
        command = {
            "zone_id": self.zone_id,
            "heating": self.heating,
            "cooling": self.cooling,
            "damper_pct": self.damper_pct,
            "setpoint_c": target,
            "measured_temp_c": measured_temp_c,
        }
        self.last_command = command
        return command


def load_zones(path: str) -> dict[str, ZoneController]:
    """Load zone controllers from a JSON seed file."""
    import json

    with open(path, encoding="utf-8") as fh:
        raw = json.load(fh)
    zones = {}
    for item in raw["zones"]:
        zones[item["zone_id"]] = ZoneController(
            zone_id=item["zone_id"],
            name=item["name"],
            setpoint_c=item["setpoint_c"],
            occupied=item.get("occupied", True),
            firmware_version=item.get("firmware_version", "1.4.2"),
        )
    return zones
