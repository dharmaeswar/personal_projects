"""Tests for the event model and synthetic generator."""

from linux_sensor.events import EventKind, generate_events


def test_generated_events_are_timestamp_ordered():
    events = generate_events(200, seed=7)
    stamps = [e.timestamp for e in events]
    assert stamps == sorted(stamps)


def test_event_ids_are_sequential():
    events = generate_events(100, seed=7)
    assert [e.event_id for e in events] == list(range(len(events)))


def test_generator_is_deterministic():
    a = generate_events(150, seed=7)
    b = generate_events(150, seed=7)
    assert [(e.kind, e.pid, e.exe) for e in a] == [(e.kind, e.pid, e.exe) for e in b]


def test_planted_unsigned_exec_pattern_present():
    events = generate_events(500, seed=7)
    bad = [e for e in events if e.exe == "/tmp/.hidden/updater"]
    assert len(bad) == 2
    kinds = {e.kind for e in bad}
    assert kinds == {EventKind.PROCESS_EXEC, EventKind.NETWORK_CONNECT}
    assert all(not e.signed for e in bad)


def test_planted_file_burst_present():
    events = generate_events(500, seed=7)
    burst = [e for e in events if e.path.startswith("/etc/shadow.")]
    assert len(burst) == 12
    assert burst[-1].timestamp - burst[0].timestamp < 1.0
