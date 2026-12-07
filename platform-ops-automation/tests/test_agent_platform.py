"""Tests for ops.agent_platform — multi-tenant agent platform component."""

import pytest

from ops.agent_platform import (
    CircuitBreaker,
    ContractField,
    ErrorBudget,
    RetryPolicy,
    ServiceVersion,
    adoption_guidance,
    capacity_headroom,
    check_compatibility,
    remediation_plan,
)


def _v(version, fields, tenants=None):
    return ServiceVersion(
        service="agent-platform",
        version=version,
        fields=[ContractField(name, req) for name, req in fields],
        tenants=tenants or [],
    )


# -------------------------------------------------------------- compatibility

def test_compatible_add_optional_field():
    old = _v("1.0.0", [("prompt", True), ("model", True)])
    new = _v("1.1.0", [("prompt", True), ("model", True), ("tools", False)])
    assert check_compatibility(new, old) == []


def test_breaking_removed_required_field():
    old = _v("1.0.0", [("prompt", True), ("model", True)])
    new = _v("2.0.0", [("prompt", True)])
    assert check_compatibility(new, old) == ["removed required field 'model'"]


def test_breaking_optional_becomes_required():
    old = _v("1.0.0", [("prompt", True), ("tools", False)])
    new = _v("1.1.0", [("prompt", True), ("tools", True)])
    assert check_compatibility(new, old) == ["field 'tools' changed from optional to required"]


def test_dropping_optional_field_is_compatible():
    old = _v("1.0.0", [("prompt", True), ("debug", False)])
    new = _v("1.1.0", [("prompt", True)])
    assert check_compatibility(new, old) == []


def test_compatible_plan_is_wave_rollout():
    old = _v("1.0.0", [("prompt", True)])
    new = _v("1.1.0", [("prompt", True), ("tools", False)])
    plan = remediation_plan(new, old)
    assert plan["strategy"] == "wave-rollout"
    assert plan["breaking"] == []
    assert any("10%" in step for step in plan["steps"])


def test_breaking_plan_pins_and_migrates():
    old = _v("1.0.0", [("prompt", True), ("model", True)], tenants=["acme", "globex"])
    new = _v("2.0.0", [("prompt", True)])
    plan = remediation_plan(new, old)
    assert plan["strategy"] == "pin-and-migrate"
    assert plan["breaking"] == ["removed required field 'model'"]
    assert any("Pin" in step for step in plan["steps"])
    assert any("Dual-run" in step for step in plan["steps"])


def test_adoption_guidance_names_required_fields():
    version = _v("1.1.0", [("prompt", True), ("model", True), ("tools", False)])
    text = adoption_guidance(version, "acme")
    assert "acme" in text and "prompt" in text and "model" in text and "tools" in text


# -------------------------------------------------------------- error budget

def test_error_budget_healthy():
    budget = ErrorBudget("agent-invoke", 99.9, total_requests=100_000, failed_requests=20)
    assert budget.allowed_failures == pytest.approx(100.0)
    assert budget.consumed_percent == pytest.approx(20.0)
    assert budget.burn_alert() == "ok: error budget healthy"


def test_error_budget_half_consumed_opens_ticket():
    budget = ErrorBudget("agent-invoke", 99.9, total_requests=100_000, failed_requests=60)
    assert budget.burn_alert() == "ticket: error budget half consumed"


def test_error_budget_exhausted_pages():
    budget = ErrorBudget("agent-invoke", 99.9, total_requests=100_000, failed_requests=150)
    assert budget.remaining_percent == 0.0
    assert budget.burn_alert() == "page: error budget exhausted"


# ---------------------------------------------------------------- resilience

def test_retry_policy_retries_5xx_within_attempts():
    policy = RetryPolicy(max_attempts=3, base_delay_ms=100)
    assert policy.should_retry(503, 1) is True
    assert policy.should_retry(503, 3) is False
    assert policy.should_retry(400, 1) is False
    assert policy.delay_ms(1) == 100
    assert policy.delay_ms(2) == 200
    assert policy.delay_ms(3) == 400


def test_retry_delay_caps_at_max():
    policy = RetryPolicy(max_attempts=10, base_delay_ms=1000, max_delay_ms=5000)
    assert policy.delay_ms(9) == 5000


def test_circuit_breaker_opens_after_threshold():
    breaker = CircuitBreaker(failure_threshold=3, reset_after_ticks=10)
    assert breaker.allow_call(tick=0) is True
    breaker.record_failure(tick=1)
    breaker.record_failure(tick=2)
    breaker.record_failure(tick=3)
    assert breaker.state == "open"
    assert breaker.allow_call(tick=5) is False


def test_circuit_breaker_half_open_probe_success_closes():
    breaker = CircuitBreaker(failure_threshold=2, reset_after_ticks=10)
    breaker.record_failure(tick=0)
    breaker.record_failure(tick=1)
    assert breaker.allow_call(tick=12) is True  # half-open probe
    assert breaker.state == "half-open"
    breaker.record_success(tick=12)
    assert breaker.state == "closed"
    assert breaker.allow_call(tick=13) is True


def test_circuit_breaker_half_open_probe_failure_reopens():
    breaker = CircuitBreaker(failure_threshold=2, reset_after_ticks=10)
    breaker.record_failure(tick=0)
    breaker.record_failure(tick=1)
    assert breaker.allow_call(tick=12) is True
    breaker.record_failure(tick=12)
    assert breaker.state == "open"
    assert breaker.allow_call(tick=13) is False


def test_circuit_breaker_success_resets_failure_count():
    breaker = CircuitBreaker(failure_threshold=3, reset_after_ticks=10)
    breaker.record_failure(tick=0)
    breaker.record_failure(tick=1)
    breaker.record_success(tick=2)
    breaker.record_failure(tick=3)
    breaker.record_failure(tick=4)
    assert breaker.state == "closed"


# ------------------------------------------------------------------ capacity

def test_capacity_headroom_forecasts_days():
    result = capacity_headroom([100.0, 110.0, 120.0, 130.0], capacity=200.0)
    assert result["days_until_full"] == 7
    assert result["recommendation"] == "scale out soon"


def test_capacity_headroom_flat_usage_needs_no_scaleout():
    result = capacity_headroom([100.0, 100.0, 100.0], capacity=200.0)
    assert result["days_until_full"] is None
    assert "no scale-out" in result["recommendation"]


def test_capacity_headroom_at_capacity_scales_now():
    result = capacity_headroom([190.0, 200.0, 210.0], capacity=200.0)
    assert result["days_until_full"] == 0
    assert "scale out now" in result["recommendation"]


def test_capacity_headroom_needs_data():
    assert capacity_headroom([], 200.0)["days_until_full"] is None
    assert capacity_headroom([150.0], 200.0)["days_until_full"] is None
