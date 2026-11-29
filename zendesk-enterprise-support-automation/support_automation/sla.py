"""SLA engine: first-response and resolution targets in business minutes.

Business hours are Monday-Friday 09:00-17:00 America/New_York with a small
list of US federal holidays. Time outside business hours does not burn SLA
budget. Breach state is computed from the ticket's age inside business
hours, never from wall-clock age alone.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .tickets import Priority

ET = ZoneInfo("America/New_York")
BUSINESS_START_HOUR = 9
BUSINESS_END_HOUR = 17

# US federal holidays observed in the demo calendar (2026 dates).
HOLIDAYS_2026 = {
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-05-25", "2026-06-19",
    "2026-07-03", "2026-09-07", "2026-10-12", "2026-11-11", "2026-11-26",
    "2026-12-25",
}


@dataclass(frozen=True)
class SlaPolicy:
    priority: Priority
    first_response_minutes: int
    resolution_minutes: int


DEFAULT_POLICIES = {
    Priority.URGENT: SlaPolicy(Priority.URGENT, 30, 240),
    Priority.HIGH: SlaPolicy(Priority.HIGH, 60, 480),
    Priority.NORMAL: SlaPolicy(Priority.NORMAL, 240, 1440),
    Priority.LOW: SlaPolicy(Priority.LOW, 480, 2880),
}


def is_business_time(moment: datetime) -> bool:
    local = moment.astimezone(ET)
    if local.weekday() >= 5:  # Saturday / Sunday
        return False
    if local.date().isoformat() in HOLIDAYS_2026:
        return False
    return BUSINESS_START_HOUR <= local.hour < BUSINESS_END_HOUR


def business_minutes_between(start: datetime, end: datetime) -> int:
    """Business minutes elapsed from start to end (0 when end <= start)."""
    if end <= start:
        return 0
    total = 0
    cursor = start
    while cursor < end:
        step = min(end, cursor + timedelta(minutes=15))
        # Count the 15-minute slice only if its midpoint is in business hours.
        if is_business_time(cursor + timedelta(minutes=7, seconds=30)):
            total += 15
        cursor = step
    return total


@dataclass
class SlaState:
    policy: SlaPolicy
    first_response_due_in_min: int
    resolution_due_in_min: int
    first_response_breached: bool
    resolution_breached: bool

    @property
    def breached(self) -> bool:
        return self.first_response_breached or self.resolution_breached


def evaluate_sla(priority: Priority, created_at: datetime,
                 now: datetime, first_response_at: datetime | None = None,
                 solved_at: datetime | None = None) -> SlaState:
    policy = DEFAULT_POLICIES[priority]
    elapsed = business_minutes_between(created_at, now)
    first_response_elapsed = (
        business_minutes_between(created_at, first_response_at)
        if first_response_at is not None else elapsed
    )
    resolution_elapsed = (
        business_minutes_between(created_at, solved_at)
        if solved_at is not None else elapsed
    )
    return SlaState(
        policy=policy,
        first_response_due_in_min=policy.first_response_minutes - first_response_elapsed,
        resolution_due_in_min=policy.resolution_minutes - resolution_elapsed,
        first_response_breached=first_response_elapsed > policy.first_response_minutes,
        resolution_breached=resolution_elapsed > policy.resolution_minutes,
    )


def next_business_start(moment: datetime) -> datetime:
    """Next business-hours start at or after the given moment (returned in UTC)."""
    cursor = moment.astimezone(ET)
    for _ in range(10):  # at most ~10 days out, covers long weekends
        if is_business_time(cursor):
            return cursor.astimezone(timezone.utc)
        # Jump to 09:00 the next day, or 09:00 today if before hours.
        if cursor.hour < BUSINESS_START_HOUR and cursor.weekday() < 5 \
                and cursor.date().isoformat() not in HOLIDAYS_2026:
            cursor = cursor.replace(hour=BUSINESS_START_HOUR, minute=0,
                                    second=0, microsecond=0)
            if cursor >= moment.astimezone(ET):
                return cursor.astimezone(timezone.utc)
        nxt = (cursor + timedelta(days=1)).replace(
            hour=BUSINESS_START_HOUR, minute=0, second=0, microsecond=0)
        cursor = nxt
    raise ValueError("no business start found within 10 days")
