"""Azure policy engine: governance guardrails over an Azure plan.

Mirrors ``sentinel.py`` for Azure: private endpoints, workload identity,
Key Vault hardening, registry trust, TLS-only data tiers and the cost
cap. A plan passes only when every policy returns no violations.
"""

from __future__ import annotations

from .azure_modules import (
    ALLOWED_AZURE_LOCATIONS,
    AZURE_MONTHLY_COST_CAP_USD,
    AZURE_REQUIRED_TAGS,
)

# Modules whose data must only be reachable through a private endpoint.
PRIVATE_ENDPOINT_MODULES = ("key-vault", "storage-account", "redis-cache")


def policy_azure_required_tags(plan):
    """Every Azure plan must carry all required tags."""
    missing = [tag for tag in AZURE_REQUIRED_TAGS if not plan["tags"].get(tag)]
    if missing:
        return [f"missing required tags: {', '.join(missing)}"]
    return []


def policy_azure_allowed_location(plan):
    """Workloads may only run in approved Azure regions."""
    if plan["location"] not in ALLOWED_AZURE_LOCATIONS:
        return [f"location {plan['location']!r} is not in the approved list "
                f"{list(ALLOWED_AZURE_LOCATIONS)}"]
    return []


def policy_private_endpoints(plan):
    """Sensitive data tiers must be reachable only through a private endpoint."""
    if plan["module"] in PRIVATE_ENDPOINT_MODULES:
        if not plan["inputs"].get("private_endpoint_enabled"):
            return [f"{plan['module']} must use a private endpoint: "
                    "private_endpoint_enabled must be true"]
    return []


def policy_aks_identity_and_networking(plan):
    """AKS clusters must use workload identity and a network policy."""
    if plan["module"] != "aks-cluster":
        return []
    violations = []
    if not plan["inputs"].get("workload_identity_enabled"):
        violations.append("aks-cluster must enable workload identity: "
                          "workload_identity_enabled must be true")
    if not plan["inputs"].get("network_policy"):
        violations.append("aks-cluster must set a network policy")
    return violations


def policy_key_vault_hardening(plan):
    """Key Vault must use RBAC authorization and purge protection."""
    if plan["module"] != "key-vault":
        return []
    violations = []
    if not plan["inputs"].get("rbac_authorization_enabled"):
        violations.append("key-vault must use RBAC authorization: "
                          "rbac_authorization_enabled must be true")
    if not plan["inputs"].get("purge_protection_enabled"):
        violations.append("key-vault must enable purge protection: "
                          "purge_protection_enabled must be true")
    if plan["inputs"].get("network_default_action") != "Deny":
        violations.append("key-vault network default action must be Deny")
    return violations


def policy_tls_only(plan):
    """Data tiers must refuse non-TLS access and public blob access."""
    violations = []
    if plan["module"] == "storage-account":
        if plan["inputs"].get("allow_blob_public_access"):
            violations.append("storage-account must block public blob access: "
                              "allow_blob_public_access must be false")
        if plan["inputs"].get("min_tls_version") != "TLS1_2":
            violations.append("storage-account must require TLS 1.2 minimum")
    if plan["module"] == "redis-cache":
        if plan["inputs"].get("enable_non_ssl_port"):
            violations.append("redis-cache must disable the non-SSL port: "
                              "enable_non_ssl_port must be false")
    return violations


def policy_registry_trust(plan):
    """Container registries must disable the admin user and require signed images."""
    if plan["module"] != "container-registry":
        return []
    violations = []
    if plan["inputs"].get("admin_enabled"):
        violations.append("container-registry admin user must be disabled: "
                          "admin_enabled must be false")
    if not plan["inputs"].get("trust_policy_enabled"):
        violations.append("container-registry must enable content trust: "
                          "trust_policy_enabled must be true")
    return violations


def policy_azure_cost_cap(plan):
    """A single Azure module must stay under the monthly cost cap."""
    cost = plan["estimated_monthly_usd"]
    if cost > AZURE_MONTHLY_COST_CAP_USD:
        return [f"estimated cost ${cost}/month exceeds the "
                f"${AZURE_MONTHLY_COST_CAP_USD} cap"]
    return []


def policy_monitor_alerts(plan):
    """Azure Monitor must define alert rules and an SLO availability target."""
    if plan["module"] != "azure-monitor":
        return []
    violations = []
    if not plan["inputs"].get("alert_rules"):
        violations.append("azure-monitor must define at least one alert rule")
    target = plan["inputs"].get("slo_availability_target", 0)
    if target < 99.0:
        violations.append(f"azure-monitor SLO availability target {target} is below 99.0")
    return violations


AZURE_POLICIES = {
    "required-tags": policy_azure_required_tags,
    "allowed-location": policy_azure_allowed_location,
    "private-endpoints": policy_private_endpoints,
    "aks-identity-networking": policy_aks_identity_and_networking,
    "key-vault-hardening": policy_key_vault_hardening,
    "tls-only": policy_tls_only,
    "registry-trust": policy_registry_trust,
    "cost-cap": policy_azure_cost_cap,
    "monitor-alerts": policy_monitor_alerts,
}


def evaluate_azure(plan, policy_names=None):
    """Evaluate ``plan`` against the named Azure policies (all, by default).

    Returns a dict: {"passed": bool, "violations": [{"policy": ..., "message": ...}]}.
    """
    names = policy_names if policy_names is not None else sorted(AZURE_POLICIES)
    violations = []
    for name in names:
        if name not in AZURE_POLICIES:
            raise ValueError(f"unknown Azure policy: {name!r}")
        for message in AZURE_POLICIES[name](plan):
            violations.append({"policy": name, "message": message})
    return {"passed": not violations, "violations": violations}
