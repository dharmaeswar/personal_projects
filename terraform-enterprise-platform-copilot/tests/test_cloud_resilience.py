"""Tests for platform_copilot.cloud_resilience (Fannie Mae JR3060 update)."""

import pytest

from platform_copilot.cloud_resilience import (
    failover_plan,
    kpi_report,
    render_sop,
    right_size_capacity,
    validate_ecs_service,
)


def good_spec(**overrides):
    spec = {
        "name": "pricing-api",
        "cpu": 1024,
        "memory_mib": 4096,
        "availability_zones": ["us-east-1a", "us-east-1b"],
        "desired_count": 4,
        "minimum_healthy_percent": 75,
        "deployment_circuit_breaker": True,
        "health_check_path": "/health",
        "log_group": "/ecs/pricing-api",
        "encryption_at_rest": True,
        "task_role_policy": [
            {"sid": "ReadInputs", "actions": ["s3:GetObject"],
             "resources": ["arn:aws:s3:::inputs/*"]},
        ],
    }
    spec.update(overrides)
    return spec


def test_good_spec_passes():
    assert validate_ecs_service(good_spec()) == []


def test_single_az_and_small_count_flagged():
    problems = validate_ecs_service(good_spec(
        availability_zones=["us-east-1a"], desired_count=1))
    assert any("2 Availability Zones" in p for p in problems)
    assert any("desired_count" in p for p in problems)


def test_invalid_fargate_sizing_flagged():
    problems = validate_ecs_service(good_spec(cpu=1024, memory_mib=512))
    assert any("outside Fargate range" in p for p in problems)
    problems = validate_ecs_service(good_spec(cpu=999))
    assert any("not a valid Fargate cpu" in p for p in problems)


def test_wildcard_iam_and_missing_controls_flagged():
    problems = validate_ecs_service(good_spec(
        deployment_circuit_breaker=False, encryption_at_rest=False,
        task_role_policy=[{"sid": "Admin", "actions": ["*"],
                           "resources": ["*"]}]))
    assert any("circuit breaker" in p for p in problems)
    assert any("encryption_at_rest" in p for p in problems)
    assert any("wildcard" in p for p in problems)


def test_right_size_scales_out_on_hot_cpu():
    samples = [{"cpu": 0.9, "memory": 0.4}] * 10
    out = right_size_capacity(samples, current_tasks=4)
    assert out["binding_resource"] == "cpu"
    assert out["recommended_tasks"] == 6  # ceil(4 * 0.9 / 0.65)
    assert out["action"] == "scale_out"


def test_right_size_never_below_ha_floor():
    samples = [{"cpu": 0.05, "memory": 0.05}] * 5
    out = right_size_capacity(samples, current_tasks=4)
    assert out["recommended_tasks"] == 2
    assert out["action"] == "scale_in"


def test_right_size_rejects_empty():
    with pytest.raises(ValueError):
        right_size_capacity([])


def test_failover_redistributes_evenly():
    plan = failover_plan(good_spec(desired_count=5), "us-east-1a")
    assert plan["viable"] is True
    assert plan["tasks_per_az"] == {"us-east-1b": 5}
    assert plan["total_tasks_after"] == 5
    assert plan["min_healthy_tasks"] == 4  # ceil(5 * 75%)


def test_failover_unknown_az_rejected():
    with pytest.raises(ValueError):
        failover_plan(good_spec(), "us-west-2a")


def test_kpi_report_budget():
    ok = kpi_report([{"requests": 10000, "errors": 50, "p95_ms": 210.0}])
    assert ok["within_budget"] is True
    assert ok["error_rate"] == 0.005
    bad = kpi_report([{"requests": 10000, "errors": 500, "p95_ms": 900.0}])
    assert bad["within_budget"] is False
    assert bad["worst_p95_ms"] == 900.0


def test_render_sop_reflects_validation():
    assert "PASS — no problems." in render_sop(good_spec())
    bad = render_sop(good_spec(availability_zones=["us-east-1a"]))
    assert "FAIL —" in bad and "2 Availability Zones" in bad
