"""Live-event EKS traffic-spike readiness for the Platform Ops demo.

Models the pre-event checks an SRE runs before a high-profile live
streaming / advertising event on an Amazon EKS platform: forecast
request rate vs pod capacity, HPA ceiling, node-group headroom,
load-balancer target health, Route 53 failover wiring, and
security-group / IAM least-privilege guardrails. Produces a
go / no-go report with every blocker listed.

Demo project. All inputs are synthetic dicts supplied by the caller;
no AWS account, EKS cluster, load balancer or DNS zone is contacted,
and no production SRE, Go, Ansible or on-call experience is claimed.
The automation here is Python, matching the verified skill set.
"""

import math

HEADROOM_FACTOR = 1.3          # forecast must fit with 30% spare capacity
MIN_HEALTHY_TARGET_RATIO = 0.9
ADMIN_PORTS = (22, 3389)
WILDCARD_ACTIONS = ("*", "iam:*", "eks:*", "ec2:*")


def pods_needed(forecast_rps, rps_per_pod):
    """Pods required for forecast_rps at rps_per_pod, with headroom."""
    if forecast_rps <= 0 or rps_per_pod <= 0:
        raise ValueError("forecast_rps and rps_per_pod must be positive")
    return math.ceil(forecast_rps * HEADROOM_FACTOR / rps_per_pod)


def capacity_check(spec):
    """Forecast vs HPA ceiling and node-group pod capacity."""
    errors, warnings = [], []
    need = pods_needed(spec["forecast_rps"], spec["rps_per_pod"])
    hpa_max = spec.get("hpa_max_replicas", 0)
    if hpa_max < need:
        errors.append(
            f"HPA max {hpa_max} replicas below {need} pods needed "
            f"for {spec['forecast_rps']} rps with headroom")
    node_capacity = spec.get("node_count", 0) * spec.get("pods_per_node", 0)
    if node_capacity < need:
        errors.append(
            f"node capacity {node_capacity} pods below {need} needed; "
            "scale the node group before the event")
    elif node_capacity < need * 1.2:
        warnings.append("node capacity within 20% of pods needed; "
                        "little room for a node loss during the event")
    if spec.get("hpa_min_replicas", 0) < math.ceil(need / 2):
        warnings.append("HPA min below half the pods needed; "
                        "pre-scale before the traffic spike")
    return {"pods_needed": need, "errors": errors, "warnings": warnings}


def network_check(spec):
    """Load balancer, Route 53 and security-group guardrails."""
    errors, warnings = [], []
    total = spec.get("alb_targets_total", 0)
    healthy = spec.get("alb_targets_healthy", 0)
    if total <= 0 or healthy / total < MIN_HEALTHY_TARGET_RATIO:
        errors.append(f"ALB healthy targets {healthy}/{total} below "
                      f"{int(MIN_HEALTHY_TARGET_RATIO * 100)}%")
    if not spec.get("route53_health_check"):
        errors.append("no Route 53 health check on the event record")
    if not spec.get("route53_failover_record"):
        warnings.append("no Route 53 failover record; single-region risk")
    for rule in spec.get("security_group_ingress", []):
        if rule.get("cidr") == "0.0.0.0/0" and rule.get("port") in ADMIN_PORTS:
            errors.append(f"security group opens admin port "
                          f"{rule['port']} to 0.0.0.0/0")
        if rule.get("cidr") == "0.0.0.0/0" and rule.get("port") not in (80, 443):
            warnings.append(f"security group opens port {rule.get('port')} "
                            "to 0.0.0.0/0")
    return {"errors": errors, "warnings": warnings}


def iam_check(spec):
    """IAM least-privilege: no wildcard actions on the node/pod role."""
    errors = []
    for action in spec.get("iam_actions", []):
        if action in WILDCARD_ACTIONS or action.endswith(":*"):
            errors.append(f"IAM policy grants wildcard action {action!r}")
    if spec.get("iam_resource") == "*":
        errors.append("IAM policy resource is '*' (unscoped)")
    return {"errors": errors, "warnings": []}


def event_readiness(spec):
    """Full go / no-go report for one live-event platform spec."""
    checks = [capacity_check(spec), network_check(spec), iam_check(spec)]
    errors = [e for c in checks for e in c["errors"]]
    warnings = [w for c in checks for w in c["warnings"]]
    return {
        "service": spec.get("service", "unnamed"),
        "pods_needed": checks[0]["pods_needed"],
        "decision": "GO" if not errors else "NO-GO",
        "errors": errors,
        "warnings": warnings,
    }


def _demo():
    ready = {
        "service": "streaming-ad-decision", "forecast_rps": 20000,
        "rps_per_pod": 500, "hpa_min_replicas": 30, "hpa_max_replicas": 80,
        "node_count": 12, "pods_per_node": 30,
        "alb_targets_total": 60, "alb_targets_healthy": 59,
        "route53_health_check": True, "route53_failover_record": True,
        "security_group_ingress": [{"port": 443, "cidr": "0.0.0.0/0"}],
        "iam_actions": ["eks:DescribeCluster", "s3:GetObject"],
        "iam_resource": "arn:aws:s3:::event-config/*",
    }
    blocked = dict(ready, service="legacy-ad-ingest", hpa_max_replicas=20,
                   alb_targets_healthy=40, route53_health_check=False,
                   security_group_ingress=[{"port": 22, "cidr": "0.0.0.0/0"}],
                   iam_actions=["eks:*"], iam_resource="*")
    for spec in (ready, blocked):
        report = event_readiness(spec)
        print(f"{report['service']}: {report['decision']} "
              f"(pods needed {report['pods_needed']})")
        for e in report["errors"]:
            print(f"  ERROR: {e}")
        for w in report["warnings"]:
            print(f"  warn: {w}")


if __name__ == "__main__":
    _demo()
