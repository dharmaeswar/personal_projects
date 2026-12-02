"""Tests for multi-region platform reliability: region scoring,
failover readiness, and the platform roll-up."""

from __future__ import annotations

import pytest

from deployment_guardrails.multi_region import (
    FailoverPlan,
    RegionHealth,
    evaluate_region,
    failover_ready,
    platform_verdict,
)


def region(**overrides) -> RegionHealth:
    base = {
        "region": "us-east-1",
        "cloud": "aws",
        "availability": 0.9995,
        "p99_latency_ms": 180,
        "error_rate": 0.0004,
        "replication_lag_s": 12,
    }
    base.update(overrides)
    return RegionHealth(**base)


def plan(**overrides) -> FailoverPlan:
    base = {
        "primary": "us-east-1",
        "secondary": "us-west-2",
        "rto_minutes": 30,
        "rpo_seconds": 120,
        "last_drill_days_ago": 21,
        "drill_passed": True,
    }
    base.update(overrides)
    return FailoverPlan(**base)


def test_healthy_region_has_no_reasons() -> None:
    verdict = evaluate_region(region())
    assert verdict.status == "healthy"
    assert verdict.reasons == []


def test_low_availability_takes_region_down() -> None:
    verdict = evaluate_region(region(availability=0.985))
    assert verdict.status == "down"
    assert any("availability" in r for r in verdict.reasons)


def test_availability_between_99_and_999_is_degraded() -> None:
    verdict = evaluate_region(region(availability=0.995))
    assert verdict.status == "degraded"


def test_high_p99_latency_takes_region_down() -> None:
    verdict = evaluate_region(region(p99_latency_ms=1500))
    assert verdict.status == "down"


def test_p99_between_500_and_1000_is_degraded() -> None:
    verdict = evaluate_region(region(p99_latency_ms=750))
    assert verdict.status == "degraded"


def test_high_error_rate_takes_region_down() -> None:
    verdict = evaluate_region(region(error_rate=0.02))
    assert verdict.status == "down"


def test_replication_lag_above_300s_takes_region_down() -> None:
    verdict = evaluate_region(region(replication_lag_s=400))
    assert verdict.status == "down"


def test_unknown_cloud_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown cloud"):
        evaluate_region(region(cloud="oracle"))


def test_failover_ready_when_all_checks_pass() -> None:
    ready, gaps = failover_ready(plan())
    assert ready is True
    assert gaps == []


def test_failed_drill_blocks_failover() -> None:
    ready, gaps = failover_ready(plan(drill_passed=False))
    assert ready is False
    assert any("drill did not pass" in g for g in gaps)


def test_stale_drill_blocks_failover() -> None:
    ready, gaps = failover_ready(plan(last_drill_days_ago=120))
    assert ready is False
    assert any("120 days ago" in g for g in gaps)


def test_rto_and_rpo_over_target_block_failover() -> None:
    ready, gaps = failover_ready(plan(rto_minutes=90, rpo_seconds=600))
    assert ready is False
    assert len(gaps) == 2


def test_platform_healthy_when_all_regions_healthy_and_failover_ready() -> None:
    verdict = platform_verdict([evaluate_region(region())], failover_ready(plan()))
    assert verdict["status"] == "healthy"


def test_platform_down_when_any_region_down() -> None:
    verdict = platform_verdict(
        [evaluate_region(region()), evaluate_region(region(region="eu-west-1", availability=0.98))],
        failover_ready(plan()),
    )
    assert verdict["status"] == "down"
    assert "eu-west-1" in verdict["summary"]


def test_platform_degraded_when_failover_not_ready() -> None:
    verdict = platform_verdict(
        [evaluate_region(region())], failover_ready(plan(drill_passed=False))
    )
    assert verdict["status"] == "degraded"
    assert "failover not ready" in verdict["summary"]
