from datetime import datetime, timezone

from support_automation.sla import (
    DEFAULT_POLICIES, business_minutes_between, evaluate_sla, is_business_time,
    next_business_start,
)
from support_automation.tickets import Priority

UTC = timezone.utc


def dt(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=UTC)


def test_business_time_weekday_hours():
    # Monday 2026-11-30 15:00 UTC = 10:00 ET (business hours).
    assert is_business_time(dt(2026, 11, 30, 15)) is True


def test_business_time_weekend():
    # Saturday 2026-11-28 15:00 UTC.
    assert is_business_time(dt(2026, 11, 28, 15)) is False


def test_business_time_outside_hours():
    # Monday 2026-11-30 02:00 UTC = 21:00 ET Sunday night.
    assert is_business_time(dt(2026, 11, 30, 2)) is False


def test_business_time_holiday():
    # Thanksgiving 2026-11-26 15:00 UTC = 10:00 ET.
    assert is_business_time(dt(2026, 11, 26, 15)) is False


def test_business_minutes_within_one_hour():
    start = dt(2026, 11, 30, 15)  # 10:00 ET
    end = dt(2026, 11, 30, 16)    # 11:00 ET
    assert business_minutes_between(start, end) == 60


def test_business_minutes_weekend_counts_zero():
    start = dt(2026, 11, 28, 15)  # Saturday 10:00 ET
    end = dt(2026, 11, 28, 17)    # Saturday 12:00 ET
    assert business_minutes_between(start, end) == 0


def test_business_minutes_across_night_counts_business_only():
    start = dt(2026, 11, 30, 15)  # Mon 10:00 ET
    end = dt(2026, 12, 1, 15)     # Tue 10:00 ET
    # Mon 10:00-17:00 = 420, Tue 09:00-10:00 = 60.
    assert business_minutes_between(start, end) == 480


def test_business_minutes_reversed_is_zero():
    assert business_minutes_between(dt(2026, 11, 30, 16), dt(2026, 11, 30, 15)) == 0


def test_default_policies_ordered_by_priority():
    assert DEFAULT_POLICIES[Priority.URGENT].first_response_minutes == 30
    assert DEFAULT_POLICIES[Priority.LOW].resolution_minutes == 2880
    assert (DEFAULT_POLICIES[Priority.URGENT].resolution_minutes
            < DEFAULT_POLICIES[Priority.LOW].resolution_minutes)


def test_evaluate_sla_not_breached_inside_window():
    created = dt(2026, 11, 30, 15)
    state = evaluate_sla(Priority.HIGH, created, dt(2026, 11, 30, 15, 30))
    assert state.breached is False
    assert state.first_response_due_in_min == 30


def test_evaluate_sla_breached_after_target():
    created = dt(2026, 11, 30, 15)  # Mon 10:00 ET
    state = evaluate_sla(Priority.URGENT, created, dt(2026, 11, 30, 17))
    assert state.first_response_breached is True
    assert state.resolution_breached is False  # 120 < 240


def test_evaluate_sla_uses_first_response_time_when_given():
    created = dt(2026, 11, 30, 15)
    state = evaluate_sla(Priority.URGENT, created, dt(2026, 11, 30, 17),
                         first_response_at=dt(2026, 11, 30, 15, 20))
    assert state.first_response_breached is False
    assert state.resolution_breached is False


def test_next_business_start_from_weekend():
    # Saturday 2026-11-28 15:00 UTC -> Monday 2026-11-30 09:00 ET = 14:00 UTC.
    nxt = next_business_start(dt(2026, 11, 28, 15))
    assert (nxt.year, nxt.month, nxt.day, nxt.hour) == (2026, 11, 30, 14)


def test_next_business_start_before_hours_same_day():
    # Monday 2026-11-30 12:00 UTC = 07:00 ET -> 09:00 ET = 14:00 UTC.
    nxt = next_business_start(dt(2026, 11, 30, 12))
    assert (nxt.year, nxt.month, nxt.day, nxt.hour) == (2026, 11, 30, 14)
