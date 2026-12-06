"""Tests for pre-deploy validation (added Dec 6, 2026, Salesforce JR355528)."""

import pytest

from platform_copilot.validation import (
    DeploymentPlan,
    validate_deployment,
    validate_plan_dict,
)


def _good_plan(**overrides):
    data = {
        "cloud": "aws",
        "region": "us-east-1",
        "modules": ("vpc", "eks-cluster"),
        "node_count": 3,
        "replicas": 2,
        "health_check": True,
        "rollback_plan": True,
    }
    data.update(overrides)
    return DeploymentPlan(**data)


def test_good_plan_ships():
    report = validate_deployment(_good_plan())
    assert report.ships
    assert report.failures == []
    assert report.warnings == []


def test_unknown_module_blocks():
    report = validate_deployment(_good_plan(modules=("vpc", "no-such-module")))
    assert not report.ships
    assert [f.name for f in report.failures] == ["known-modules"]
    assert "no-such-module" in report.failures[0].detail


def test_bad_region_blocks():
    report = validate_deployment(_good_plan(region="ap-south-1"))
    assert not report.ships
    assert [f.name for f in report.failures] == ["allowed-region"]


def test_unknown_cloud_blocks_region_check():
    report = validate_deployment(_good_plan(cloud="oracle", region="us-east-1"))
    assert not report.ships
    assert "allowed-region" in [f.name for f in report.failures]


def test_too_few_nodes_blocks():
    report = validate_deployment(_good_plan(node_count=2))
    assert not report.ships
    assert "min-nodes" in [f.name for f in report.failures]


def test_too_few_replicas_blocks():
    report = validate_deployment(_good_plan(replicas=1))
    assert not report.ships
    assert "min-replicas" in [f.name for f in report.failures]


def test_missing_health_check_blocks():
    report = validate_deployment(_good_plan(health_check=False))
    assert not report.ships
    assert "min-nodes" not in [f.name for f in report.failures]
    assert "health-check" in [f.name for f in report.failures]


def test_missing_rollback_plan_blocks():
    report = validate_deployment(_good_plan(rollback_plan=False))
    assert not report.ships
    assert "rollback-plan" in [f.name for f in report.failures]


def test_critical_service_needs_multi_region():
    report = validate_deployment(_good_plan(critical=True, multi_region=False))
    assert not report.ships
    assert "multi-region" in [f.name for f in report.failures]
    report = validate_deployment(_good_plan(critical=True, multi_region=True))
    assert report.ships


def test_non_critical_service_skips_multi_region():
    report = validate_deployment(_good_plan(critical=False, multi_region=False))
    assert report.ships
    assert "multi-region" not in [c.name for c in report.checks]


def test_single_module_is_warning_not_blocking():
    report = validate_deployment(_good_plan(modules=("vpc",)))
    assert report.ships
    assert [w.name for w in report.warnings] == ["single-module-warning"]


def test_multiple_failures_all_reported():
    report = validate_deployment(_good_plan(
        node_count=1, replicas=1, health_check=False, rollback_plan=False,
    ))
    assert len(report.failures) == 4
    assert not report.ships


def test_azure_modules_validated_against_azure_registry():
    plan = _good_plan(
        cloud="azure", region="eastus",
        modules=("aks-cluster", "key-vault"),
    )
    assert validate_deployment(plan).ships
    plan = _good_plan(
        cloud="azure", region="eastus", modules=("vpc",),
    )
    assert not validate_deployment(plan).ships


def test_validate_plan_dict():
    report = validate_plan_dict({
        "cloud": "aws",
        "region": "us-west-2",
        "modules": ["vpc", "rds-postgres"],
        "node_count": 4,
        "replicas": 3,
        "health_check": True,
        "rollback_plan": True,
    })
    assert report.ships
    with pytest.raises(KeyError):
        validate_plan_dict({"cloud": "aws"})
