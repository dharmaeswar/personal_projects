from platform_copilot.azure_modules import render_azure_plan
from platform_copilot.azure_policies import evaluate_azure


def test_clean_aks_plan_passes():
    plan = render_azure_plan("aks-cluster")
    assert evaluate_azure(plan)["passed"] is True


def test_clean_key_vault_plan_passes():
    plan = render_azure_plan("key-vault")
    assert evaluate_azure(plan)["passed"] is True


def test_missing_tags_flagged():
    plan = render_azure_plan("aks-cluster", tags={"owner": "", "cost-center": "", "environment": ""})
    result = evaluate_azure(plan, ["required-tags"])
    assert result["passed"] is False
    assert "missing required tags" in result["violations"][0]["message"]


def test_unapproved_location_flagged():
    plan = render_azure_plan("aks-cluster", location="westeurope")
    result = evaluate_azure(plan, ["allowed-location"])
    assert result["passed"] is False


def test_public_storage_endpoint_flagged():
    plan = render_azure_plan("storage-account", inputs={"private_endpoint_enabled": False})
    result = evaluate_azure(plan, ["private-endpoints"])
    assert result["passed"] is False
    assert "private endpoint" in result["violations"][0]["message"]


def test_aks_without_workload_identity_flagged():
    plan = render_azure_plan("aks-cluster", inputs={"workload_identity_enabled": False})
    result = evaluate_azure(plan, ["aks-identity-networking"])
    assert result["passed"] is False


def test_key_vault_without_purge_protection_flagged():
    plan = render_azure_plan("key-vault", inputs={"purge_protection_enabled": False})
    result = evaluate_azure(plan, ["key-vault-hardening"])
    assert result["passed"] is False


def test_public_blob_access_flagged():
    plan = render_azure_plan("storage-account", inputs={"allow_blob_public_access": True})
    result = evaluate_azure(plan, ["tls-only"])
    assert result["passed"] is False


def test_non_ssl_redis_port_flagged():
    plan = render_azure_plan("redis-cache", inputs={"enable_non_ssl_port": True})
    result = evaluate_azure(plan, ["tls-only"])
    assert result["passed"] is False


def test_registry_admin_user_flagged():
    plan = render_azure_plan("container-registry", inputs={"admin_enabled": True})
    result = evaluate_azure(plan, ["registry-trust"])
    assert result["passed"] is False


def test_monitor_without_alerts_flagged():
    plan = render_azure_plan("azure-monitor", inputs={"alert_rules": []})
    result = evaluate_azure(plan, ["monitor-alerts"])
    assert result["passed"] is False


def test_monitor_low_slo_flagged():
    plan = render_azure_plan("azure-monitor", inputs={"slo_availability_target": 95.0})
    result = evaluate_azure(plan, ["monitor-alerts"])
    assert result["passed"] is False


def test_unknown_policy_raises():
    plan = render_azure_plan("aks-cluster")
    try:
        evaluate_azure(plan, ["no-such-policy"])
    except ValueError as exc:
        assert "unknown Azure policy" in str(exc)
    else:
        raise AssertionError("expected ValueError for unknown policy")
