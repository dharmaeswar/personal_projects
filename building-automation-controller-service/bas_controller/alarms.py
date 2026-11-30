"""Fault and alarm detection for BAS controllers.

The checks model the software / hardware / firmware interaction issues a
BAS engineer debugs with diagnostic tools: a stuck sensor, a zone that
stays out of band, a damper that does not move after a command, a
controller that stops reporting (comms loss), and stale indoor-air
quality (high CO2). Each alarm carries a plain-language reason and a
severity so a technician knows what to check first.
"""

from __future__ import annotations

from dataclasses import dataclass

from .controllers import ZoneController
from .telemetry import Reading

STUCK_SENSOR_WINDOW = 6
STUCK_SENSOR_TOLERANCE_C = 0.05
OUT_OF_BAND_C = 3.0
CO2_LIMIT_PPM = 1200
COMMS_LOSS_MINUTES = 15
DAMPER_RESPONSE_TOLERANCE_PCT = 5.0


@dataclass
class Alarm:
    zone_id: str
    kind: str
    severity: str  # "critical" | "warning"
    message: str

    def as_dict(self) -> dict:
        return {
            "zone_id": self.zone_id,
            "kind": self.kind,
            "severity": self.severity,
            "message": self.message,
        }


def check_stuck_sensor(zone_id: str, temps: list[float]) -> Alarm | None:
    """A sensor that reports the same value (within tolerance) for a window."""
    if len(temps) < STUCK_SENSOR_WINDOW:
        return None
    window = temps[-STUCK_SENSOR_WINDOW:]
    if max(window) - min(window) <= STUCK_SENSOR_TOLERANCE_C:
        return Alarm(zone_id, "stuck_sensor", "critical",
                     f"temperature sensor stuck at {window[-1]:.2f} C for"
                     f" {STUCK_SENSOR_WINDOW} readings; check sensor wiring")
    return None


def check_out_of_band(zone_id: str, temp_c: float, setpoint_c: float) -> Alarm | None:
    """Zone temperature far from setpoint for a sustained period."""
    if abs(temp_c - setpoint_c) > OUT_OF_BAND_C:
        return Alarm(zone_id, "out_of_band", "warning",
                     f"zone at {temp_c:.1f} C vs setpoint {setpoint_c:.1f} C;"
                     " check heating/cooling plant and damper")
    return None


def check_damper_response(controller: ZoneController, actual_damper_pct: float) -> Alarm | None:
    """Damper did not move after the last command — actuator or firmware fault."""
    if not controller.last_command:
        return None
    commanded = controller.last_command["damper_pct"]
    if abs(actual_damper_pct - commanded) > DAMPER_RESPONSE_TOLERANCE_PCT:
        return Alarm(controller.zone_id, "damper_no_response", "critical",
                     f"damper commanded to {commanded:.0f}% but reports"
                     f" {actual_damper_pct:.0f}%; check actuator and firmware"
                     f" {controller.firmware_version}")
    return None


def check_co2(zone_id: str, co2_ppm: int) -> Alarm | None:
    if co2_ppm > CO2_LIMIT_PPM:
        return Alarm(zone_id, "high_co2", "warning",
                     f"CO2 at {co2_ppm} ppm exceeds {CO2_LIMIT_PPM} ppm;"
                     " increase fresh-air damper")
    return None


def check_comms_loss(zone_id: str, minutes_since_last_reading: float) -> Alarm | None:
    if minutes_since_last_reading > COMMS_LOSS_MINUTES:
        return Alarm(zone_id, "comms_loss", "critical",
                     f"no reading for {minutes_since_last_reading:.0f} minutes;"
                     " check controller network and firmware heartbeat")
    return None


def run_alarm_checks(controller: ZoneController, reading: Reading,
                     recent_temps: list[float],
                     minutes_since_last_reading: float = 0.0) -> list[Alarm]:
    """Run every check for one zone and return the alarms raised."""
    alarms: list[Alarm] = []
    for check in (
        check_stuck_sensor(controller.zone_id, recent_temps),
        check_out_of_band(controller.zone_id, reading.temp_c,
                          controller.effective_setpoint()),
        check_damper_response(controller, reading.damper_pct),
        check_co2(controller.zone_id, reading.co2_ppm),
        check_comms_loss(controller.zone_id, minutes_since_last_reading),
    ):
        if check is not None:
            alarms.append(check)
    return alarms
