"""Cloud-managed door access controller for an embedded access-control
device.

A Python model of the decision logic a Verkada-style door controller
runs on the device: a credential (badge or PIN) is presented, the
controller checks that the credential is active, that the presentation
time falls inside the credential's schedule, and that the door is not
in alarm — only then does it unlock the door for a bounded hold-open
window. Every decision is written to an append-only audit log, and a
watchdog reset locks the door (fail-secure): a stalled controller never
leaves a door open.

Honest scope: this is a *model* of the access decision, not real
hardware. There is no badge reader, no PIN pad, no lock relay, no
real clock and no cloud sync here: credentials are in-memory records,
times are passed in explicitly, and the door is a state machine. Real
access-control hardware, secure elements, and credential provisioning
are gaps on the author's record and are not claimed here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


# ---------------------------------------------------------------------------
# Credentials and schedules
# ---------------------------------------------------------------------------

class CredentialStatus(str, Enum):
    ACTIVE = "active"
    REVOKED = "revoked"
    EXPIRED = "expired"


@dataclass(frozen=True)
class ScheduleWindow:
    """One allowed window: weekdays 0-6 (Mon=0) and minutes of day."""

    weekdays: frozenset[int]      # e.g. frozenset({0, 1, 2, 3, 4}) = Mon-Fri
    start_minute: int             # minutes after midnight, 0-1439
    end_minute: int               # exclusive upper bound

    def __post_init__(self) -> None:
        if not 0 <= self.start_minute < 1440:
            raise ValueError(f"bad start minute: {self.start_minute}")
        if not 0 < self.end_minute <= 1440:
            raise ValueError(f"bad end minute: {self.end_minute}")
        if self.end_minute <= self.start_minute:
            raise ValueError("schedule window must end after it starts")
        if not self.weekdays or not all(0 <= d <= 6 for d in self.weekdays):
            raise ValueError(f"bad weekdays: {sorted(self.weekdays)}")

    def allows(self, weekday: int, minute: int) -> bool:
        """True when `weekday`/`minute` falls inside this window."""
        return (weekday in self.weekdays
                and self.start_minute <= minute < self.end_minute)


@dataclass
class Credential:
    """One badge or PIN, with a status and allowed schedule windows.

    An empty `windows` list means "no schedule restriction" — the
    credential is usable at any time while it is active.
    """

    credential_id: str
    kind: str                     # "badge" or "pin"
    status: CredentialStatus = CredentialStatus.ACTIVE
    windows: list[ScheduleWindow] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.kind not in ("badge", "pin"):
            raise ValueError(f"unknown credential kind: {self.kind!r}")

    def in_schedule(self, weekday: int, minute: int) -> bool:
        if not self.windows:
            return True
        return any(w.allows(weekday, minute) for w in self.windows)


# ---------------------------------------------------------------------------
# Door state machine and audit log
# ---------------------------------------------------------------------------

class DoorState(str, Enum):
    LOCKED = "locked"
    UNLOCKED = "unlocked"         # grant window open, door still shut
    OPEN = "open"
    ALARM = "alarm"               # forced entry / held open too long


class AccessError(ValueError):
    """Raised for an invalid door operation or unknown credential."""


@dataclass
class AccessEvent:
    """One append-only audit record: who, when, what, why."""

    weekday: int
    minute: int
    credential_id: str
    decision: str                 # "granted", "denied", "alarm", "system"
    reason: str


@dataclass
class DoorController:
    """A single door: credential store, lock state, audit log.

    `present()` is the only way to unlock: it denies revoked or
    expired credentials, presentations outside the credential's
    schedule, and any presentation while the door is in alarm.
    `fail_secure()` locks the door immediately — the state a watchdog
    reset must leave the door in.
    """

    door_id: str
    hold_open_s: float = 5.0
    max_open_s: float = 30.0

    def __post_init__(self) -> None:
        self.credentials: dict[str, Credential] = {}
        self.state: DoorState = DoorState.LOCKED
        self.audit: list[AccessEvent] = []
        self._unlocked_since: float | None = None
        self._opened_since: float | None = None
        self.time_s: float = 0.0

    # -- credential store ------------------------------------------------

    def enroll(self, credential: Credential) -> None:
        """Add a credential; duplicate ids are rejected."""
        if credential.credential_id in self.credentials:
            raise AccessError(
                f"credential already enrolled: {credential.credential_id}")
        self.credentials[credential.credential_id] = credential

    def revoke(self, credential_id: str) -> None:
        """Revoke a credential; later presentations are denied."""
        cred = self._lookup(credential_id)
        cred.status = CredentialStatus.REVOKED

    def _lookup(self, credential_id: str) -> Credential:
        cred = self.credentials.get(credential_id)
        if cred is None:
            raise AccessError(f"unknown credential: {credential_id}")
        return cred

    # -- access decisions -------------------------------------------------

    def present(self, credential_id: str, weekday: int,
                minute: int) -> bool:
        """Present a credential; True grants access and unlocks the door.

        Unknown credentials are denied and audited; nothing is raised
        for a denied presentation — the door simply stays locked.
        """
        cred = self.credentials.get(credential_id)
        if cred is None:
            self._audit(weekday, minute, credential_id, "denied",
                        "unknown credential")
            return False
        if self.state is DoorState.ALARM:
            self._audit(weekday, minute, credential_id, "denied",
                        "door in alarm")
            return False
        if cred.status is not CredentialStatus.ACTIVE:
            self._audit(weekday, minute, credential_id, "denied",
                        f"credential {cred.status.value}")
            return False
        if not cred.in_schedule(weekday, minute):
            self._audit(weekday, minute, credential_id, "denied",
                        "outside schedule")
            return False
        self.state = DoorState.UNLOCKED
        self._unlocked_since = self.time_s
        self._audit(weekday, minute, credential_id, "granted",
                    "access granted")
        return True

    # -- physical door events ----------------------------------------------

    def door_opened(self) -> None:
        """The door was physically opened; only valid while unlocked."""
        if self.state is not DoorState.UNLOCKED:
            self.state = DoorState.ALARM
            self.audit.append(AccessEvent(-1, -1, "", "alarm",
                                          "forced entry: door opened "
                                          "while locked"))
            return
        self.state = DoorState.OPEN
        self._opened_since = self.time_s

    def door_closed(self) -> None:
        """The door shut; it relocks immediately."""
        if self.state is DoorState.OPEN:
            self.state = DoorState.LOCKED
            self._opened_since = None
            self._unlocked_since = None

    def tick(self, dt_s: float = 1.0) -> None:
        """Advance simulated time; enforce hold-open and max-open limits.

        An unlock grant expires after `hold_open_s` (door relocks);
        a door held open longer than `max_open_s` raises an alarm.
        """
        self.time_s += dt_s
        if (self.state is DoorState.UNLOCKED
                and self._unlocked_since is not None
                and self.time_s - self._unlocked_since > self.hold_open_s):
            self.state = DoorState.LOCKED
            self._unlocked_since = None
            self.audit.append(AccessEvent(-1, -1, "", "system",
                                          "grant window expired; door "
                                          "relocked"))
        if (self.state is DoorState.OPEN
                and self._opened_since is not None
                and self.time_s - self._opened_since > self.max_open_s):
            self.state = DoorState.ALARM
            self.audit.append(AccessEvent(-1, -1, "", "alarm",
                                          "door held open past limit"))

    def fail_secure(self) -> None:
        """Lock the door now — the state a watchdog reset must leave it in."""
        self.state = DoorState.LOCKED
        self._unlocked_since = None
        self._opened_since = None
        self.audit.append(AccessEvent(-1, -1, "", "system",
                                      "fail-secure: watchdog reset locked "
                                      "the door"))

    def clear_alarm(self) -> None:
        """Clear an alarm back to locked; only valid from alarm state."""
        if self.state is not DoorState.ALARM:
            raise AccessError(
                f"cannot clear alarm from {self.state.value}")
        self.state = DoorState.LOCKED

    # -- helpers -------------------------------------------------------------

    def _audit(self, weekday: int, minute: int, credential_id: str,
               decision: str, reason: str) -> None:
        self.audit.append(AccessEvent(weekday, minute, credential_id,
                                      decision, reason))

    def audit_summary(self) -> dict:
        """Counts of granted / denied / alarm / system audit records."""
        counts = {"granted": 0, "denied": 0, "alarm": 0, "system": 0}
        for event in self.audit:
            counts[event.decision] = counts.get(event.decision, 0) + 1
        return {
            "door_id": self.door_id,
            "state": self.state.value,
            "credentials": len(self.credentials),
            **counts,
            "audit_records": len(self.audit),
        }
