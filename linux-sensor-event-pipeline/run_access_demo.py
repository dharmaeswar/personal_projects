"""Demo: cloud-managed door access control on an embedded device.

Drives one DoorController through a working day: a badge grants access
inside business hours, a revoked badge and an after-hours badge are
denied, a PIN opens the door, a forced entry raises an alarm, and a
watchdog reset leaves the door fail-secure (locked).
"""

from linux_sensor.access import (
    Credential,
    CredentialStatus,
    DoorController,
    ScheduleWindow,
)

MON_FRI = frozenset({0, 1, 2, 3, 4})


def main() -> None:
    door = DoorController("door-01")
    door.enroll(Credential("badge-101", "badge",
                           windows=[ScheduleWindow(MON_FRI, 8 * 60, 18 * 60)]))
    door.enroll(Credential("badge-102", "badge",
                           status=CredentialStatus.REVOKED))
    door.enroll(Credential("pin-201", "pin"))

    print("badge-101 Mon 09:00:", door.present("badge-101", 0, 9 * 60))
    door.door_opened()
    print("door state after open:", door.state.value)
    door.door_closed()
    print("door state after close:", door.state.value)

    print("badge-101 Mon 19:00:", door.present("badge-101", 0, 19 * 60))
    print("badge-102 Mon 09:00:", door.present("badge-102", 0, 9 * 60))
    print("badge-999 Mon 09:00:", door.present("badge-999", 0, 9 * 60))

    print("pin-201 Mon 09:00:", door.present("pin-201", 0, 9 * 60))
    door.door_opened()
    door.tick(door.max_open_s + 1.0)  # held open too long
    print("door state after held open:", door.state.value)
    door.clear_alarm()
    door.fail_secure()  # watchdog reset: door must end locked
    print("door state after fail-secure:", door.state.value)
    print("audit:", door.audit_summary())


if __name__ == "__main__":
    main()
