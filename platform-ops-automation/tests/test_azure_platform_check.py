"""Tests for ops.azure_platform_check — Azure platform configuration
checks (AKS, Key Vault, Container Registry, cost model, data safety,
tenancy). All inputs are synthetic demo configs; no real Azure
subscription is used.
"""

from ops.azure_platform_check import (
    check_aks_cluster,
    check_container_registry,
    check_cost_model,
    check_data_safety,
    check_key_vault,
    check_platform,
    check_tenancy,
    demo_config,
    platform_report,
)


def _statuses(checks):
    return {c["name"]: c["status"] for c in checks}


def _good_aks():
    return {
        "version": "1.31",
        "node_pool_version": "1.30",
        "public_api_access": False,
        "workload_identity": True,
        "network_policy": True,
        "node_pools": [
            {"name": "system", "zones": ["1", "2", "3"],
             "min_size": 2, "autoscaling": True},
        ],
    }


def test_demo_config_passes():
    checks = check_platform(demo_config())
    failures = [c for c in checks if c["status"] != "pass"]
    assert not failures, failures
    assert platform_report(demo_config()).startswith(
        f"{len(checks)}/{len(checks)} Azure platform checks passed"
    )


def test_aks_public_api_fails():
    cfg = _good_aks()
    cfg["public_api_access"] = True
    assert _statuses(check_aks_cluster(cfg))["aks-private-api"] == "fail"


def test_aks_missing_workload_identity_fails():
    cfg = _good_aks()
    cfg["workload_identity"] = False
    assert _statuses(check_aks_cluster(cfg))["aks-workload-identity"] == "fail"


def test_aks_old_version_fails():
    cfg = _good_aks()
    cfg["version"] = "1.26"
    assert _statuses(check_aks_cluster(cfg))["aks-version-supported"] == "fail"


def test_aks_upgrade_skew_too_large_fails():
    cfg = _good_aks()
    cfg["node_pool_version"] = "1.28"
    assert _statuses(check_aks_cluster(cfg))["aks-upgrade-skew"] == "fail"


def test_aks_single_zone_fails():
    cfg = _good_aks()
    cfg["node_pools"] = [
        {"name": "system", "zones": ["1"], "min_size": 2, "autoscaling": True},
    ]
    assert _statuses(check_aks_cluster(cfg))["aks-multi-zone-nodes"] == "fail"


def test_key_vault_open_network_fails():
    cfg = {
        "rbac_authorization": True,
        "purge_protection": True,
        "private_endpoint": True,
        "default_network_action": "Allow",
    }
    assert _statuses(check_key_vault(cfg))["keyvault-network-deny"] == "fail"


def test_key_vault_no_purge_protection_fails():
    cfg = {
        "rbac_authorization": True,
        "purge_protection": False,
        "private_endpoint": True,
        "default_network_action": "Deny",
    }
    assert _statuses(check_key_vault(cfg))["keyvault-purge-protection"] == "fail"


def test_acr_admin_user_fails():
    cfg = {
        "admin_user_enabled": True,
        "private_endpoint": True,
        "sku": "Premium",
    }
    assert _statuses(check_container_registry(cfg))["acr-admin-disabled"] == "fail"


def test_acr_basic_sku_fails():
    cfg = {
        "admin_user_enabled": False,
        "private_endpoint": False,
        "sku": "Basic",
    }
    statuses = _statuses(check_container_registry(cfg))
    assert statuses["acr-sku-supports-private-endpoint"] == "fail"
    assert statuses["acr-private-endpoint"] == "fail"


def test_cost_model_over_budget_fails():
    cfg = {
        "environment": "dev",
        "resources": [{"name": "aks", "monthly_usd": 900.00}],
        "budget_alert_usd": 600,
    }
    assert _statuses(check_cost_model(cfg))["cost-within-budget"] == "fail"


def test_cost_model_no_budget_alert_fails():
    cfg = {
        "environment": "dev",
        "resources": [{"name": "aks", "monthly_usd": 100.00}],
        "budget_alert_usd": None,
    }
    assert _statuses(check_cost_model(cfg))["cost-budget-alert-set"] == "fail"


def test_data_safety_real_data_fails():
    cfg = {
        "data_class": "production",
        "phi_safe_telemetry": True,
        "secrets_source": "key-vault",
        "audit_logging": True,
    }
    assert _statuses(check_data_safety(cfg))["data-synthetic-only"] == "fail"


def test_data_safety_secrets_not_in_vault_fails():
    cfg = {
        "data_class": "synthetic",
        "phi_safe_telemetry": True,
        "secrets_source": "env-file",
        "audit_logging": True,
    }
    assert _statuses(check_data_safety(cfg))["secrets-via-keyvault"] == "fail"


def test_tenancy_pooled_without_isolation_fails():
    cfg = {"mode": "pooled", "namespace_isolation": False}
    assert _statuses(check_tenancy(cfg))["tenancy-pooled-isolation"] == "fail"


def test_tenancy_dedicated_without_cluster_fails():
    cfg = {"mode": "dedicated", "dedicated_cluster": False}
    assert _statuses(check_tenancy(cfg))["tenancy-dedicated-resources"] == "fail"


def test_tenancy_unknown_mode_fails():
    cfg = {"mode": "shared"}
    assert _statuses(check_tenancy(cfg))["tenancy-mode-known"] == "fail"
