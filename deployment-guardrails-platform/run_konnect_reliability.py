"""Runner: Konnect-style platform reliability summary.

Evaluates the synthetic demo platform end to end -- three regions
across AWS and GCP, four data stores (PostgreSQL, Redis, ClickHouse,
Druid), three gateway routes and two mesh services, plus SLI/SLO
tracking with a Prometheus-format export -- and prints one summary
per layer. All numbers are synthetic demo inputs; nothing here
contacts a real cloud, cluster, database, gateway, or metrics
endpoint.

Usage:  python run_konnect_reliability.py
"""

from __future__ import annotations

from deployment_guardrails.data_layer import DataStore, layer_summary
from deployment_guardrails.gateway_mesh import (
    GatewayRoute,
    MeshService,
    evaluate_mesh_service,
    gateway_summary,
    mesh_summary,
)
from deployment_guardrails.multi_region import (
    FailoverPlan,
    RegionHealth,
    evaluate_region,
    failover_ready,
    platform_verdict,
)
from deployment_guardrails.observability import (
    SLIObservation,
    export_prometheus_text,
    slo_alert,
    slo_compliance,
)

# Synthetic demo regions: us-east-1 is healthy, eu-west-1 is degraded
# (p99 latency and replication lag over their healthy thresholds), and
# ap-southeast-1 is down (availability below 99%).
DEMO_REGIONS = [
    RegionHealth("us-east-1", "aws", 0.9996, 180, 0.0004, 12),
    RegionHealth("eu-west-1", "gcp", 0.9992, 640, 0.0008, 95),
    RegionHealth("ap-southeast-1", "azure", 0.9870, 420, 0.0040, 40),
]

DEMO_FAILOVER = FailoverPlan(
    primary="us-east-1",
    secondary="us-west-2",
    rto_minutes=30,
    rpo_seconds=120,
    last_drill_days_ago=21,
    drill_passed=True,
)

# Synthetic demo data stores: Redis is failing on cache hit rate,
# ClickHouse is degraded on query latency; Postgres and Druid are healthy.
DEMO_STORES = [
    DataStore("pg-primary", "postgresql", {
        "connection_saturation_pct": 45, "replication_lag_s": 2, "backup_age_hours": 6,
    }),
    DataStore("redis-cache", "redis", {
        "hit_rate": 0.74, "evictions_per_min": 180, "memory_pct": 88,
    }),
    DataStore("clickhouse-analytics", "clickhouse", {
        "query_p99_ms": 720, "pending_merges": 8,
    }),
    DataStore("druid-events", "druid", {
        "ingestion_lag_s": 45, "unloaded_segments": 0,
    }),
]

# Synthetic demo gateway routes: search is degraded on latency,
# billing is down on an unhealthy upstream.
DEMO_ROUTES = [
    GatewayRoute("/api/v1/orders", 120, 0.0002, True, True),
    GatewayRoute("/api/v1/search", 700, 0.0009, True, True),
    GatewayRoute("/api/v1/billing", 300, 0.0005, False, True),
]

DEMO_MESH = [
    MeshService("checkout-api", True, True, True),
    MeshService("billing-worker", True, False, True),
]

# Synthetic demo SLIs: checkout meets its SLO, search missed it.
DEMO_SLIS = [
    SLIObservation("checkout-api", 9990, 10000, 0.999),
    SLIObservation("search-api", 9980, 10000, 0.999),
]


def main() -> int:
    print("== Regions ==")
    verdicts = [evaluate_region(r) for r in DEMO_REGIONS]
    for v in verdicts:
        detail = f" ({'; '.join(v.reasons)})" if v.reasons else ""
        print(f"  {v.region}: {v.status}{detail}")
    failover = failover_ready(DEMO_FAILOVER)
    print(f"  failover {DEMO_FAILOVER.primary} -> {DEMO_FAILOVER.secondary}: "
          f"{'ready' if failover[0] else 'NOT ready: ' + '; '.join(failover[1])}")
    platform = platform_verdict(verdicts, failover)
    print(f"  platform: {platform['status']} — {platform['summary']}")

    print("\n== Data layer ==")
    layer = layer_summary(DEMO_STORES)
    for name, status in layer["per_store"].items():
        print(f"  {name}: {status}")
    print(f"  data layer: {layer['overall']}")

    print("\n== Gateway & mesh ==")
    routes = gateway_summary(DEMO_ROUTES)
    print(f"  routes: {routes['counts']['healthy']} healthy, "
          f"{routes['counts']['degraded']} degraded, {routes['counts']['down']} down")
    if routes["down_routes"]:
        print(f"  down routes: {', '.join(routes['down_routes'])}")
    mesh = mesh_summary(DEMO_MESH)
    print(f"  mesh services checked: {mesh['services_checked']}")
    if mesh["failing"]:
        print(f"  mesh failing: {'; '.join(mesh['failing'])}")

    print("\n== SLOs ==")
    for obs in DEMO_SLIS:
        result = slo_compliance(obs)
        alert = slo_alert(obs)
        print(f"  {obs.service}: SLI {result['ratio']:.2%} vs SLO {result['slo_target']:.2%}, "
              f"error budget {result['error_budget_remaining_pct']}% remaining"
              + (f" — {alert['severity'].upper()}: {alert['detail']}" if alert else " — meets SLO"))
    print("\n== Prometheus export ==")
    print(export_prometheus_text(DEMO_SLIS), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
