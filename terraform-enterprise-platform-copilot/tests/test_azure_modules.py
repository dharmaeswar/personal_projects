import pytest

from platform_copilot.azure_modules import (
    AzureModuleError,
    get_azure_module,
    list_azure_modules,
    render_azure_plan,
)


def test_registry_lists_eight_azure_modules():
    assert list_azure_modules() == [
        "aks-cluster",
        "app-service",
        "azure-monitor",
        "container-registry",
        "key-vault",
        "redis-cache",
        "service-bus",
        "storage-account",
    ]


def test_get_azure_module_returns_copy():
    module = get_azure_module("aks-cluster")
    module["inputs"]["node_count"] = 99
    assert get_azure_module("aks-cluster")["inputs"]["node_count"] == 3


def test_unknown_azure_module_raises():
    with pytest.raises(AzureModuleError):
        get_azure_module("gcp-bucket")


def test_render_azure_plan_defaults():
    plan = render_azure_plan("aks-cluster")
    assert plan["module"] == "aks-cluster"
    assert plan["version"] == "2.3.0"
    assert plan["inputs"]["workload_identity_enabled"] is True
    assert plan["inputs"]["network_policy"] == "azure"
    assert plan["location"] == "eastus"
    assert plan["tags"]["owner"] == "platform-team"


def test_render_azure_plan_overrides_inputs():
    plan = render_azure_plan("key-vault", inputs={"soft_delete_retention_days": 30})
    assert plan["inputs"]["soft_delete_retention_days"] == 30
    assert plan["inputs"]["purge_protection_enabled"] is True


def test_render_azure_plan_rejects_unknown_input():
    with pytest.raises(AzureModuleError):
        render_azure_plan("storage-account", inputs={"not_a_setting": True})


def test_azure_monitor_carries_slo_and_alerts():
    plan = render_azure_plan("azure-monitor")
    assert plan["inputs"]["slo_availability_target"] == 99.9
    assert "high-error-rate" in plan["inputs"]["alert_rules"]
