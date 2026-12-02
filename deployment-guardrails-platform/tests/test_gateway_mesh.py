"""Tests for gateway and mesh health: route scoring and mesh
posture checks."""

from __future__ import annotations

import pytest

from deployment_guardrails.gateway_mesh import (
    GatewayRoute,
    MeshService,
    evaluate_mesh_service,
    evaluate_route,
    gateway_summary,
    mesh_summary,
)


def route(**overrides) -> GatewayRoute:
    base = {
        "route": "/api/v1/orders",
        "p99_latency_ms": 120,
        "error_rate": 0.0002,
        "upstream_healthy": True,
        "plugins_ok": True,
    }
    base.update(overrides)
    return GatewayRoute(**base)


def mesh(**overrides) -> MeshService:
    base = {
        "name": "checkout-api",
        "mtls_enabled": True,
        "policy_current": True,
        "sidecar_healthy": True,
    }
    base.update(overrides)
    return MeshService(**base)


def test_healthy_route_has_no_reasons() -> None:
    verdict = evaluate_route(route())
    assert verdict.status == "healthy"
    assert verdict.reasons == []


def test_unhealthy_upstream_takes_route_down() -> None:
    verdict = evaluate_route(route(upstream_healthy=False))
    assert verdict.status == "down"
    assert any("upstream" in r for r in verdict.reasons)


def test_p99_above_1000ms_takes_route_down() -> None:
    assert evaluate_route(route(p99_latency_ms=1500)).status == "down"


def test_p99_between_500_and_1000ms_is_degraded() -> None:
    assert evaluate_route(route(p99_latency_ms=700)).status == "degraded"


def test_error_rate_above_1pct_takes_route_down() -> None:
    assert evaluate_route(route(error_rate=0.02)).status == "down"


def test_broken_plugin_degrades_route() -> None:
    verdict = evaluate_route(route(plugins_ok=False))
    assert verdict.status == "degraded"
    assert any("plugin" in r for r in verdict.reasons)


def test_error_rate_must_be_a_fraction() -> None:
    with pytest.raises(ValueError, match="error_rate"):
        evaluate_route(route(error_rate=1.5))


def test_mesh_service_passes_all_three_checks() -> None:
    findings = evaluate_mesh_service(mesh())
    assert all(f.status == "pass" for f in findings)
    assert {f.check for f in findings} == {"mtls", "policy", "sidecar"}


def test_mtls_off_is_a_mesh_fail() -> None:
    findings = evaluate_mesh_service(mesh(mtls_enabled=False))
    assert next(f for f in findings if f.check == "mtls").status == "fail"


def test_stale_policy_is_a_mesh_fail() -> None:
    findings = evaluate_mesh_service(mesh(policy_current=False))
    assert next(f for f in findings if f.check == "policy").status == "fail"


def test_gateway_summary_counts_statuses() -> None:
    summary = gateway_summary(
        [
            route(),
            route(route="/api/v1/search", p99_latency_ms=700),
            route(route="/api/v1/billing", upstream_healthy=False),
        ]
    )
    assert summary["counts"] == {"healthy": 1, "degraded": 1, "down": 1}
    assert summary["down_routes"] == ["/api/v1/billing"]
    assert summary["degraded_routes"] == ["/api/v1/search"]


def test_mesh_summary_names_failing_services() -> None:
    summary = mesh_summary([mesh(), mesh(name="billing-worker", sidecar_healthy=False)])
    assert summary["services_checked"] == 2
    assert summary["failing"] == ["billing-worker (sidecar)"]
