"""Tests for infra inventory / IPAM / telemetry data-quality module."""
import pytest

from observability.infra_inventory import (
    Asset, IpamRegistry, MetricPoint, health_summary, reconcile_inventory,
    recurring_failures, validate_telemetry)


def test_allocate_and_overlap_rejected():
    reg = IpamRegistry()
    reg.allocate("10.20.0.0/24", "network-team", "dc fabric")
    with pytest.raises(ValueError):
        reg.allocate("10.20.0.128/25", "security-team")
    reg.allocate("10.20.1.0/24", "security-team")
    assert len(reg.allocations) == 2


def test_find_free_and_utilization():
    reg = IpamRegistry()
    reg.allocate("10.20.0.0/24", "network-team")
    assert reg.find_free("10.20.0.0/22", 24) == "10.20.1.0/24"
    assert reg.utilization("10.20.0.0/22") == 0.25
    full = IpamRegistry()
    full.allocate("10.20.0.0/24", "a")
    assert full.find_free("10.20.0.0/24", 25) is None


def test_conflicts_report():
    reg = IpamRegistry()
    reg.allocate("10.20.0.0/24", "network-team")
    hits = reg.conflicts(["10.20.0.0/25", "10.30.0.0/24"])
    assert hits == [("10.20.0.0/25", "10.20.0.0/24", "network-team")]


EXPECTED = [Asset("A1", "host1", "dc-east", "compute", 100),
            Asset("A2", "host2", "dc-east", "network", 100),
            Asset("A3", "host3", "dc-west", "security", 100)]


def test_reconcile_missing_unexpected_stale_mismatch():
    observed = [Asset("A1", "host1", "dc-east", "compute", 2000),
                Asset("A2", "host2", "dc-west", "network", 2000),
                Asset("A9", "host9", "dc-east", "compute", 10)]
    report = reconcile_inventory(EXPECTED, observed, now_minute=2000)
    assert report["missing"] == ["A3"]
    assert report["unexpected"] == ["A9"]
    assert report["stale"] == ["A9"]
    assert report["mismatched"] == ["A2"]
    assert report["matched"] == 1


def test_reconcile_clean():
    report = reconcile_inventory(EXPECTED, EXPECTED, now_minute=200)
    assert report["matched"] == 3
    assert report["missing"] == report["unexpected"] == []


POINTS = ([MetricPoint(m, "network", "packets_count", 100 + m)
           for m in range(90, 100)] +
          [MetricPoint(m, "security", "alerts_count", 1)
           for m in (90, 91, 94)] +
          [MetricPoint(50, "datacenter", "power_kw", 400.0)])


def test_validate_telemetry_stale_gap_missing_source():
    report = validate_telemetry(
        POINTS, now_minute=100,
        expected_sources=("network", "security", "datacenter", "infra"))
    assert "datacenter/power_kw" in report["stale_series"]
    assert report["missing_sources"] == ["infra"]
    gap = [g for g in report["gaps"] if g["series"] == "security/alerts_count"]
    assert gap[0]["missing_minutes"] == [92, 93]
    assert report["points_checked"] == len(POINTS)


def test_validate_telemetry_invalid_negative_count():
    pts = [MetricPoint(99, "network", "errors_count", -3)]
    report = validate_telemetry(pts, now_minute=100)
    assert report["invalid_values"] == ["network/errors_count@99=-3"]


def test_recurring_failures_and_health_summary():
    results = [(m, "api-health", m % 3 != 0) for m in range(30)] + \
              [(m, "db-health", True) for m in range(30)]
    assert recurring_failures(results) == [("api-health", 10)]
    summary = health_summary(results)
    assert summary["db-health"] == 1.0
    assert summary["api-health"] == round(20 / 30, 4)
