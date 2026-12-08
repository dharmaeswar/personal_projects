"""Tests for the deploy stage: IaC plan validation, artifact promotion,
deploy targets, incident automation, and the end-to-end deploy_service
flow. All inputs are supplied by the tests; nothing contacts a cloud.
"""
import pytest

from ci_orchestrator.deploy import (
    ArtifactRegistry,
    IncidentTracker,
    deploy_service,
    deploy_target,
    validate_terraform_plan,
)

DIGEST = "sha256:" + "a1b2c3d4" * 8


def _plan(changes):
    return {"resource_changes": changes}


def test_clean_plan_allowed_with_counts():
    result = validate_terraform_plan(_plan([
        {"address": "module.vpc.aws_vpc.main", "action": "create",
         "type": "aws_vpc", "protected": False},
        {"address": "module.svc.kubernetes_deployment.api",
         "action": "update", "type": "kubernetes_deployment",
         "protected": False},
    ]))
    assert result["allowed"] is True
    assert result["summary"] == {
        "create": 1, "update": 1, "delete": 0, "replace": 0}
    assert result["blocks"] == [] and result["warnings"] == []


def test_protected_delete_blocked_without_approval():
    result = validate_terraform_plan(_plan([
        {"address": "aws_db_instance.orders", "action": "delete",
         "type": "aws_db_instance", "protected": True},
    ]))
    assert result["allowed"] is False
    assert "protected resource needs approval" in result["blocks"][0]


def test_protected_delete_allowed_with_approval():
    result = validate_terraform_plan(_plan([
        {"address": "aws_db_instance.orders", "action": "replace",
         "type": "aws_db_instance", "protected": True},
    ]), approved=True)
    assert result["allowed"] is True


def test_unapproved_delete_is_warning_not_block():
    result = validate_terraform_plan(_plan([
        {"address": "kubernetes_service.old", "action": "delete",
         "type": "kubernetes_service", "protected": False},
    ]))
    assert result["allowed"] is True
    assert len(result["warnings"]) == 1


def test_unknown_plan_action_blocked():
    result = validate_terraform_plan(_plan([
        {"address": "x.y", "action": "explode",
         "type": "x", "protected": False},
    ]))
    assert result["allowed"] is False


def test_unknown_target_rejected():
    with pytest.raises(ValueError, match="unknown deploy target"):
        deploy_target("azure-aks", "eastus", "aks-1")


def test_gke_and_eks_share_one_interface():
    gke = deploy_target("gke", "us-central1", "gke-prod")
    eks = deploy_target("eks", "us-east-1", "eks-prod")
    assert gke.platform == "Google Kubernetes Engine"
    assert eks.platform == "Amazon Elastic Kubernetes Service"
    assert gke.name != eks.name


def test_promotion_needs_passed_scan():
    registry = ArtifactRegistry()
    with pytest.raises(ValueError, match="promotion refused"):
        registry.promote("checkout-api:2.4.0", DIGEST, "failed",
                         "staging", "production")
    assert registry.promotions == []


def test_promotion_needs_pinned_digest():
    registry = ArtifactRegistry()
    with pytest.raises(ValueError, match="not pinned"):
        registry.promote("checkout-api:2.4.0", "latest", "passed",
                         "staging", "production")


def test_promotion_recorded():
    registry = ArtifactRegistry()
    record = registry.promote("checkout-api:2.4.0", DIGEST, "passed",
                              "staging", "production")
    assert record["to"] == "production"
    assert len(registry.promotions) == 1


def test_incident_ids_are_sequential():
    tracker = IncidentTracker()
    first = tracker.open("checkout-api", "deploy failed")
    second = tracker.open("search-api", "deploy failed")
    assert first["id"] == "INC-0001"
    assert second["id"] == "INC-0002"
    assert first["status"] == "open" and first["owner"] == "on-call"


def test_happy_path_deploys_to_gke():
    result = deploy_service(
        "checkout-api", "checkout-api:2.4.0", DIGEST, "passed",
        _plan([{"address": "module.svc.kubernetes_deployment.api",
                "action": "update", "type": "kubernetes_deployment",
                "protected": False}]),
        deploy_target("gke", "us-central1", "gke-prod"),
    )
    assert result["status"] == "deployed"
    assert result["target"] == "gke"
    assert result["incident"] is None
    assert result["promotion"]["digest"] == DIGEST


def test_blocked_plan_never_reaches_target_or_incident():
    incidents = IncidentTracker()
    result = deploy_service(
        "orders-db", "orders-api:1.0.0", DIGEST, "passed",
        _plan([{"address": "aws_db_instance.orders", "action": "delete",
                "type": "aws_db_instance", "protected": True}]),
        deploy_target("eks", "us-east-1", "eks-prod"),
        incidents=incidents,
    )
    assert result["status"] == "blocked"
    assert result["incident"] is None
    assert incidents.incidents == []


def test_failed_deploy_opens_incident():
    result = deploy_service(
        "search-api", "search-api:3.1.0", DIGEST, "passed",
        _plan([]),
        deploy_target("gke", "us-central1", "gke-prod", healthy=False),
    )
    assert result["status"] == "failed"
    assert result["incident"]["id"] == "INC-0001"
    assert result["incident"]["service"] == "search-api"
    assert result["incident"]["status"] == "open"


def test_failed_scan_blocks_without_incident():
    incidents = IncidentTracker()
    result = deploy_service(
        "billing-worker", "billing-worker:1.9.2", DIGEST, "failed",
        _plan([]),
        deploy_target("eks", "us-east-1", "eks-prod"),
        incidents=incidents,
    )
    assert result["status"] == "blocked"
    assert result["incident"] is None
    assert incidents.incidents == []
