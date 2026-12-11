"""Tests for ops.eks_traffic_readiness — live-event EKS readiness.

Synthetic inputs only; no real cluster or AWS account is contacted.
"""

import pytest

from ops.eks_traffic_readiness import (
    capacity_check,
    event_readiness,
    iam_check,
    network_check,
    pods_needed,
)


def good_spec(**overrides):
    spec = {
        "service": "streaming-ad-decision", "forecast_rps": 20000,
        "rps_per_pod": 500, "hpa_min_replicas": 30, "hpa_max_replicas": 80,
        "node_count": 12, "pods_per_node": 30,
        "alb_targets_total": 60, "alb_targets_healthy": 59,
        "route53_health_check": True, "route53_failover_record": True,
        "security_group_ingress": [{"port": 443, "cidr": "0.0.0.0/0"}],
        "iam_actions": ["eks:DescribeCluster", "s3:GetObject"],
        "iam_resource": "arn:aws:s3:::event-config/*",
    }
    spec.update(overrides)
    return spec


def test_pods_needed_includes_headroom():
    assert pods_needed(20000, 500) == 52  # ceil(20000*1.3/500)


def test_pods_needed_rejects_nonpositive():
    with pytest.raises(ValueError):
        pods_needed(0, 500)


def test_good_spec_is_go():
    report = event_readiness(good_spec())
    assert report["decision"] == "GO"
    assert report["errors"] == []
    assert report["pods_needed"] == 52


def test_hpa_ceiling_below_need_blocks():
    report = event_readiness(good_spec(hpa_max_replicas=20))
    assert report["decision"] == "NO-GO"
    assert any("HPA max" in e for e in report["errors"])


def test_node_capacity_below_need_blocks():
    result = capacity_check(good_spec(node_count=1))
    assert any("node capacity" in e for e in result["errors"])


def test_low_hpa_min_warns_prescale():
    result = capacity_check(good_spec(hpa_min_replicas=5))
    assert any("pre-scale" in w for w in result["warnings"])


def test_unhealthy_alb_targets_block():
    result = network_check(good_spec(alb_targets_healthy=40))
    assert any("ALB healthy" in e for e in result["errors"])


def test_missing_route53_health_check_blocks():
    result = network_check(good_spec(route53_health_check=False))
    assert any("Route 53 health check" in e for e in result["errors"])


def test_open_admin_port_blocks():
    result = network_check(good_spec(
        security_group_ingress=[{"port": 22, "cidr": "0.0.0.0/0"}]))
    assert any("admin port 22" in e for e in result["errors"])


def test_public_https_port_is_fine():
    result = network_check(good_spec())
    assert result["errors"] == [] and result["warnings"] == []


def test_wildcard_iam_action_blocks():
    result = iam_check(good_spec(iam_actions=["eks:*"]))
    assert any("wildcard" in e for e in result["errors"])


def test_unscoped_iam_resource_blocks():
    result = iam_check(good_spec(iam_resource="*"))
    assert any("unscoped" in e for e in result["errors"])


def test_blocked_spec_lists_every_blocker():
    report = event_readiness(good_spec(
        hpa_max_replicas=20, alb_targets_healthy=40,
        route53_health_check=False, iam_actions=["*"], iam_resource="*"))
    assert report["decision"] == "NO-GO"
    assert len(report["errors"]) >= 5
