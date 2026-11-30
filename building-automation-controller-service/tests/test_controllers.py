"""Tests for the BAS zone control loop (TDD: control decisions first)."""

import pytest

from bas_controller.controllers import ZoneController


def test_heating_when_below_setpoint_minus_deadband():
    zone = ZoneController("Z-1", "Test Zone", setpoint_c=22.0)
    cmd = zone.control_cycle(21.0)
    assert cmd["heating"] is True
    assert cmd["cooling"] is False
    assert cmd["damper_pct"] == 20.0


def test_cooling_when_above_setpoint_plus_deadband():
    zone = ZoneController("Z-1", "Test Zone", setpoint_c=22.0)
    cmd = zone.control_cycle(24.5)
    assert cmd["cooling"] is True
    assert cmd["heating"] is False
    assert cmd["damper_pct"] == 50.0


def test_inside_deadband_commands_nothing():
    zone = ZoneController("Z-1", "Test Zone", setpoint_c=22.0)
    cmd = zone.control_cycle(22.3)
    assert cmd["heating"] is False
    assert cmd["cooling"] is False
    assert cmd["damper_pct"] == 0.0


def test_damper_caps_at_100_percent():
    zone = ZoneController("Z-1", "Test Zone", setpoint_c=22.0)
    cmd = zone.control_cycle(30.0)
    assert cmd["damper_pct"] == 100.0


def test_unoccupied_setback_shifts_setpoint():
    zone = ZoneController("Z-1", "Test Zone", setpoint_c=22.0, occupied=False)
    assert zone.effective_setpoint() == 25.0
    cmd = zone.control_cycle(24.8)
    assert cmd["heating"] is False
    assert cmd["cooling"] is False


def test_setpoint_out_of_range_rejected():
    zone = ZoneController("Z-1", "Test Zone")
    with pytest.raises(ValueError):
        zone.set_setpoint(35.0)
    with pytest.raises(ValueError):
        zone.set_setpoint(10.0)


def test_last_command_recorded_for_fault_detection():
    zone = ZoneController("Z-1", "Test Zone", setpoint_c=22.0)
    zone.control_cycle(24.0)
    assert zone.last_command["damper_pct"] == 40.0
    assert zone.last_command["zone_id"] == "Z-1"
