"""Tests for linux_sensor.access — door access controller.

Covers credential enrolment, schedule windows, grant/deny decisions,
the lock/unlock/open state machine, hold-open expiry, held-open alarm,
forced-entry alarm, and fail-secure on watchdog reset.
"""

import pytest

from linux_sensor.access import (
    AccessError,
    Credential,
    CredentialStatus,
    DoorController,
    DoorState,
    ScheduleWindow,
)

WEEKDAYS = frozenset({0, 1, 2, 3, 4})  # Mon-Fri
BUSINESS_HOURS = ScheduleWindow(WEEKDAYS, 8 * 60, 18 * 60)


def _door() -> DoorController:
    door = DoorController("door-01")
    door.enroll(Credential("badge-1", "badge", windows=[BUSINESS_HOURS]))
    door.enroll(Credential("pin-1", "pin"))
    door.enroll(Credential("badge-2", "badge",
                           status=CredentialStatus.REVOKED))
    door.enroll(Credential("badge-3", "badge",
                           status=CredentialStatus.EXPIRED))
    return door


# -- schedules ---------------------------------------------------------------

def test_schedule_allows_inside_window():
    assert BUSINESS_HOURS.allows(0, 9 * 60) is True
    assert BUSINESS_HOURS.allows(4, 17 * 60 + 59) is True


def test_schedule_rejects_weekend_and_after_hours():
    assert BUSINESS_HOURS.allows(5, 9 * 60) is False
    assert BUSINESS_HOURS.allows(0, 18 * 60) is False
    assert BUSINESS_HOURS.allows(0, 7 * 60 + 59) is False


def test_bad_schedule_window_rejected():
    with pytest.raises(ValueError):
        ScheduleWindow(WEEKDAYS, 18 * 60, 8 * 60)
    with pytest.raises(ValueError):
        ScheduleWindow(frozenset(), 8 * 60, 18 * 60)
    with pytest.raises(ValueError):
        ScheduleWindow(frozenset({7}), 8 * 60, 18 * 60)


# -- enrolment ----------------------------------------------------------------

def test_duplicate_enrolment_rejected():
    door = _door()
    with pytest.raises(AccessError):
        door.enroll(Credential("badge-1", "badge"))


def test_unknown_credential_kind_rejected():
    with pytest.raises(ValueError):
        Credential("x-1", "fingerprint")


def test_revoke_makes_credential_deny():
    door = _door()
    door.revoke("pin-1")
    assert door.present("pin-1", 0, 9 * 60) is False
    assert door.state is DoorState.LOCKED


# -- grant / deny decisions ----------------------------------------------------

def test_active_badge_in_schedule_grants_and_unlocks():
    door = _door()
    assert door.present("badge-1", 0, 9 * 60) is True
    assert door.state is DoorState.UNLOCKED


def test_badge_outside_schedule_denied():
    door = _door()
    assert door.present("badge-1", 0, 19 * 60) is False
    assert door.state is DoorState.LOCKED


def test_badge_on_weekend_denied():
    door = _door()
    assert door.present("badge-1", 6, 10 * 60) is False


def test_unrestricted_pin_grants_any_time():
    door = _door()
    assert door.present("pin-1", 6, 23 * 60) is True


def test_revoked_credential_denied():
    door = _door()
    assert door.present("badge-2", 0, 9 * 60) is False


def test_expired_credential_denied():
    door = _door()
    assert door.present("badge-3", 0, 9 * 60) is False


def test_unknown_credential_denied_not_raised():
    door = _door()
    assert door.present("badge-99", 0, 9 * 60) is False
    assert door.state is DoorState.LOCKED


def test_denials_are_audited_with_reasons():
    door = _door()
    door.present("badge-99", 0, 9 * 60)
    door.present("badge-2", 0, 9 * 60)
    door.present("badge-1", 0, 19 * 60)
    reasons = [e.reason for e in door.audit]
    assert "unknown credential" in reasons
    assert "credential revoked" in reasons
    assert "outside schedule" in reasons
    assert all(e.decision == "denied" for e in door.audit)


# -- door state machine ---------------------------------------------------------

def test_open_then_close_relocks():
    door = _door()
    door.present("pin-1", 0, 9 * 60)
    door.door_opened()
    assert door.state is DoorState.OPEN
    door.door_closed()
    assert door.state is DoorState.LOCKED


def test_forced_entry_while_locked_alarms():
    door = _door()
    door.door_opened()
    assert door.state is DoorState.ALARM
    assert door.audit[-1].decision == "alarm"


def test_no_presentation_while_in_alarm():
    door = _door()
    door.door_opened()  # forced entry -> alarm
    assert door.present("pin-1", 0, 9 * 60) is False
    assert door.state is DoorState.ALARM


def test_clear_alarm_returns_to_locked():
    door = _door()
    door.door_opened()
    door.clear_alarm()
    assert door.state is DoorState.LOCKED
    assert door.present("pin-1", 0, 9 * 60) is True


def test_clear_alarm_from_locked_rejected():
    door = _door()
    with pytest.raises(AccessError):
        door.clear_alarm()


def test_grant_expires_after_hold_open_window():
    door = _door()
    door.present("pin-1", 0, 9 * 60)
    door.tick(door.hold_open_s + 1.0)
    assert door.state is DoorState.LOCKED


def test_door_held_open_too_long_alarms():
    door = _door()
    door.present("pin-1", 0, 9 * 60)
    door.door_opened()
    door.tick(door.max_open_s + 1.0)
    assert door.state is DoorState.ALARM


def test_fail_secure_locks_door():
    door = _door()
    door.present("pin-1", 0, 9 * 60)
    assert door.state is DoorState.UNLOCKED
    door.fail_secure()
    assert door.state is DoorState.LOCKED
    assert door.audit[-1].reason.startswith("fail-secure")


def test_audit_summary_counts():
    door = _door()
    door.present("pin-1", 0, 9 * 60)
    door.present("badge-99", 0, 9 * 60)
    summary = door.audit_summary()
    assert summary["granted"] == 1
    assert summary["denied"] == 1
    assert summary["credentials"] == 4
    assert summary["audit_records"] == 2
