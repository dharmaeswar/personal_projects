import pytest

from rhel_ops.mixed_fleet import (
    HealthSample, Host, MixedFleet, assign_shifts, handover_note, shift_covering,
)


def fleet():
    f = MixedFleet()
    f.add_host(Host("lnx-01", "linux"))
    f.add_host(Host("win-01", "windows", role="storage"))
    f.add_host(Host("lnx-02", "linux"))
    return f


def test_counts_by_os():
    assert fleet().counts_by_os() == {"linux": 2, "windows": 1}


def test_rejects_unknown_os():
    with pytest.raises(ValueError):
        Host("x-01", "macos")


def test_rejects_duplicate_hostname():
    f = fleet()
    with pytest.raises(ValueError):
        f.add_host(Host("lnx-01", "windows"))


def test_healthy_sample_triages_nothing():
    items = fleet().triage([HealthSample("lnx-01", 40, 50, 60)])
    assert items == []


def test_threshold_breach_is_warning_then_critical():
    items = fleet().triage([
        HealthSample("lnx-01", 88, 50, 60),
        HealthSample("win-01", 97, 50, 60),
    ])
    assert [(i.hostname, i.severity) for i in items] == [
        ("win-01", "critical"), ("lnx-01", "warning")]


def test_service_down_is_critical_with_os():
    items = fleet().triage([
        HealthSample("win-01", 10, 10, 10, services_down=["spooler"])])
    assert len(items) == 1
    assert items[0].severity == "critical"
    assert items[0].os_name == "windows"
    assert "spooler" in items[0].reason


def test_unknown_hostname_rejected():
    with pytest.raises(ValueError):
        fleet().triage([HealthSample("ghost-01", 10, 10, 10)])


def test_sample_percent_range_validated():
    with pytest.raises(ValueError):
        HealthSample("lnx-01", 101, 10, 10)


def test_shift_rotation_moves_lead_daily():
    team = ["a", "b", "c", "d"]
    day0 = assign_shifts(team, 0)
    day1 = assign_shifts(team, 1)
    assert day0["a"] == "production_lead" and day0["b"] == "late_support"
    assert day1["b"] == "production_lead" and day1["c"] == "late_support"
    assert list(day0.values()).count("production_lead") == 1
    assert list(day0.values()).count("late_support") == 1
    assert list(day0.values()).count("core") == 2


def test_shift_assignment_needs_three_engineers():
    with pytest.raises(ValueError):
        assign_shifts(["a", "b"], 0)


def test_shift_covering_hours():
    assert shift_covering(7) == ["production_lead"]
    assert shift_covering(12) == ["production_lead", "core", "late_support"]
    assert shift_covering(19) == ["late_support"]
    assert shift_covering(3) == []
    with pytest.raises(ValueError):
        shift_covering(24)


def test_handover_note_lists_open_items():
    items = fleet().triage([
        HealthSample("lnx-02", 10, 10, 99, services_down=["sshd"])])
    note = handover_note("core", "late_support", items)
    assert "core -> late_support" in note
    assert "lnx-02 (linux)" in note
    assert "sshd" in note
    assert "nothing open" in handover_note("late_support", "production_lead", [])
    with pytest.raises(ValueError):
        handover_note("night", "core", [])
