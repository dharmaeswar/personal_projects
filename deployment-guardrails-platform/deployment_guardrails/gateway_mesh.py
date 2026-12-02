"""Gateway and service-mesh health for an API connectivity platform
(Konnect-style): Kong Gateway routes are scored on upstream latency,
upstream error rate, upstream health and plugin health, and mesh
services are checked for mTLS, current policy and a healthy
sidecar. All inputs are synthetic demo snapshots; nothing here
talks to a real gateway, mesh, or upstream service.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Gateway route thresholds (documented, tunable).
HEALTHY_P99_MS = 500
DEGRADED_P99_MS = 1000
HEALTHY_ERROR_RATE = 0.001
DEGRADED_ERROR_RATE = 0.01


@dataclass
class GatewayRoute:
    """One gateway route's observed health over the current window."""

    route: str  # e.g. "/api/v1/orders"
    p99_latency_ms: float
    error_rate: float  # 0.0-1.0
    upstream_healthy: bool
    plugins_ok: bool


@dataclass
class RouteVerdict:
    """A route's status with the reasons behind it."""

    route: str
    status: str  # "healthy", "degraded" or "down"
    reasons: list[str] = field(default_factory=list)


def evaluate_route(route: GatewayRoute) -> RouteVerdict:
    """Score one gateway route: healthy, degraded, or down.

    Down when the upstream is unhealthy, p99 latency is above
    1000 ms, or the error rate is above 1%. Degraded when latency
    is 500-1000 ms, the error rate is 0.1-1%, or a plugin is not
    healthy. A route with no failing signal is healthy.
    """
    if not 0.0 <= route.error_rate <= 1.0:
        raise ValueError(f"error_rate must be between 0 and 1, got {route.error_rate}")
    reasons: list[str] = []
    down = False
    degraded = False
    if not route.upstream_healthy:
        down = True
        reasons.append("upstream is unhealthy")
    if route.p99_latency_ms > DEGRADED_P99_MS:
        down = True
        reasons.append(f"p99 latency {route.p99_latency_ms:.0f} ms above 1000 ms")
    elif route.p99_latency_ms > HEALTHY_P99_MS:
        degraded = True
        reasons.append(f"p99 latency {route.p99_latency_ms:.0f} ms above 500 ms")
    if route.error_rate > DEGRADED_ERROR_RATE:
        down = True
        reasons.append(f"error rate {route.error_rate:.2%} above 1%")
    elif route.error_rate > HEALTHY_ERROR_RATE:
        degraded = True
        reasons.append(f"error rate {route.error_rate:.2%} above 0.1%")
    if not route.plugins_ok:
        degraded = True
        reasons.append("one or more plugins are not healthy")
    status = "down" if down else ("degraded" if degraded else "healthy")
    return RouteVerdict(route=route.route, status=status, reasons=reasons)


@dataclass
class MeshService:
    """One service's mesh posture: mTLS, policy and sidecar health."""

    name: str
    mtls_enabled: bool
    policy_current: bool  # traffic / security policy is the latest version
    sidecar_healthy: bool


@dataclass
class MeshFinding:
    """One mesh check result for one service."""

    service: str
    check: str
    status: str  # "pass" or "fail"
    detail: str


def evaluate_mesh_service(service: MeshService) -> list[MeshFinding]:
    """Check one mesh service: mTLS on, policy current, sidecar healthy.

    mTLS off or a stale policy is a security fail; an unhealthy
    sidecar is an availability fail. All three must pass for the
    service to be mesh-healthy.
    """
    return [
        MeshFinding(
            service=service.name,
            check="mtls",
            status="pass" if service.mtls_enabled else "fail",
            detail="mTLS is enabled" if service.mtls_enabled else "mTLS is disabled",
        ),
        MeshFinding(
            service=service.name,
            check="policy",
            status="pass" if service.policy_current else "fail",
            detail="policy is current" if service.policy_current else "policy is stale",
        ),
        MeshFinding(
            service=service.name,
            check="sidecar",
            status="pass" if service.sidecar_healthy else "fail",
            detail="sidecar is healthy" if service.sidecar_healthy else "sidecar is unhealthy",
        ),
    ]


def gateway_summary(routes: list[GatewayRoute]) -> dict:
    """Count route statuses across the gateway."""
    verdicts = [evaluate_route(r) for r in routes]
    counts = {"healthy": 0, "degraded": 0, "down": 0}
    for v in verdicts:
        counts[v.status] += 1
    return {
        "counts": counts,
        "down_routes": [v.route for v in verdicts if v.status == "down"],
        "degraded_routes": [v.route for v in verdicts if v.status == "degraded"],
    }


def mesh_summary(services: list[MeshService]) -> dict:
    """Count mesh failures across services."""
    failing: list[str] = []
    for service in services:
        failed = [f.check for f in evaluate_mesh_service(service) if f.status == "fail"]
        if failed:
            failing.append(f"{service.name} ({', '.join(failed)})")
    return {"services_checked": len(services), "failing": failing}
