"""Tests for BAS fault / alarm detection."""

from bas_controller.alarms import (check_comms_loss, check_co2,
                                   check_damper_response, check_out_of_band,
                                   check_stuck_sensor)
from bas_controller.controllers import ZoneController
from bas_controller.telemetry import Reading


def _reading(**overrides):
    base = {"zone_id": "Z-1", "ts": "2026-11-30T08:00:00", "temp_c": 22.0,
            "humidity_pct": 45.0, "co2_ppm": 800, "damper_pct": 10.0}
    base.update(overrides)
    return Reading(**base)


def test_stuck_sensor_fires_after_flat_window():
    alarm = check_stuck_sensor("Z-1", [22.0, 22.01, 22.0, 22.02, 22.0, 22.01])
    assert alarm is not None
    assert alarm.kind == "stuck_sensor"
    assert alarm.severity == "critical"


def test_stuck_sensor_quiet_with_varying_temps():
    assert check_stuck_sensor("Z-1", [21.0, 22.0, 21.5, 22.5, 21.8, 22.2]) is None


def test_stuck_sensor_needs_full_window():
    assert check_stuck_sensor("Z-1", [22.0, 22.0, 22.0]) is None


def test_out_of_band_fires_beyond_3c():
    alarm = check_out_of_band("Z-1", 26.5, 22.0)
    assert alarm is not None and alarm.kind == "out_of_band"


def test_out_of_band_quiet_near_setpoint():
    assert check_out_of_band("Z-1", 23.0, 22.0) is None


def test_damper_no_response_when_actuator_stuck():
    zone = ZoneController("Z-1", "Test Zone", setpoint_c=22.0)
    zone.control_cycle(25.0)  # commands damper to 60%
    alarm = check_damper_response(zone, actual_damper_pct=0.0)
    assert alarm is not None
    assert alarm.kind == "damper_no_response"
    assert "1.4.2" in alarm.message


def test_damper_response_quiet_when_actuator_moves():
    zone = ZoneController("Z-1", "Test Zone", setpoint_c=22.0)
    zone.control_cycle(25.0)
    assert check_damper_response(zone, actual_damper_pct=58.0) is None


def test_high_co2_fires():
    alarm = check_co2("Z-1", 1500)
    assert alarm is not None and alarm.severity == "warning"


def test_comms_loss_fires_after_15_minutes():
    alarm = check_comms_loss("Z-1", 20.0)
    assert alarm is not None and alarm.kind == "comms_loss"
    assert check_comms_loss("Z-1", 5.0) is None
