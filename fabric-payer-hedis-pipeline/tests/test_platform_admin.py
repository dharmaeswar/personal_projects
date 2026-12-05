"""Tests for Fabric environment administration and DR readiness."""

import pytest

from fabric_hedis.platform_admin import (
    AccessControl, check_capacity, dr_readiness, environment_parity,
    gateway_status)


def test_capacity_warnings():
    assert check_capacity({"name": "cap1", "sku": "F64", "usage_pct": 40}) == []
    problems = check_capacity({"name": "cap1", "sku": "F64",
                               "usage_pct": 85})
    assert len(problems) == 1 and "warning" in problems[0]
    problems = check_capacity({"name": "cap1", "sku": "F64",
                               "usage_pct": 95})
    assert len(problems) == 1 and "over 90%" in problems[0]
    assert check_capacity({"name": "cap1", "usage_pct": 40}) != []


def test_gateway_status():
    assert gateway_status({"online": True, "errors_24h": 0}) == "up"
    assert gateway_status({"online": True, "errors_24h": 3}) == "degraded"
    assert gateway_status({"online": False, "errors_24h": 0}) == "down"


def test_access_only_through_groups_and_service_principals():
    ac = AccessControl()
    ac.add_group("data-engineers", ["alice", "bob"])
    ac.add_service_principal("fabric-pipeline-sp")
    ac.grant("group:data-engineers", "ep-commercial", "Contributor")
    ac.grant("sp:fabric-pipeline-sp", "ep-commercial", "Admin")
    assert ac.can_access("alice", "ep-commercial", "Contributor")
    assert not ac.can_access("carol", "ep-commercial", "Contributor")
    assert not ac.can_access("alice", "ep-commercial", "Admin")
    assert ac.can_access("fabric-pipeline-sp", "ep-commercial", "Admin")
    with pytest.raises(ValueError):
        ac.grant("alice", "ep-commercial", "Contributor")
    with pytest.raises(ValueError):
        ac.grant("group:unknown", "ep-commercial", "Viewer")


def test_dr_ready_environment_has_no_gaps():
    env = {"rto_hours": 4, "rpo_hours": 1, "backup_enabled": True,
           "geo_redundant_storage": True, "last_recovery_test_days_ago": 30,
           "runbook_present": True}
    assert dr_readiness(env) == []


def test_dr_gaps_are_named():
    gaps = dr_readiness({"rto_hours": 4, "backup_enabled": False,
                         "geo_redundant_storage": True,
                         "last_recovery_test_days_ago": 120,
                         "runbook_present": False})
    assert "RPO is not defined" in gaps
    assert "backup is not enabled" in gaps
    assert any("120 days ago" in g for g in gaps)
    assert "recovery runbook is missing" in gaps


def test_environment_parity_flags_drift():
    envs = {
        "prod": {"capacity_sku": "F64", "region": "Central US",
                 "gateway": "gw-prod"},
        "dev": {"capacity_sku": "F2", "region": "Central US",
                "gateway": "gw-prod"},
        "staging": {"capacity_sku": "F64", "region": "Central US",
                    "gateway": "gw-prod"},
    }
    drift = environment_parity(envs)
    assert len(drift) == 1
    assert drift[0].startswith("dev: capacity_sku")
