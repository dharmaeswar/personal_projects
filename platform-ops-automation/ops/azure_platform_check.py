"""Azure platform configuration checks for the Platform Ops Automation
demo project.

Validates a synthetic Azure platform config (plain dicts) against the
checks a DevOps engineer runs on an Azure-hosted application platform:
AKS cluster settings, Key Vault, Container Registry, data tiers
(Cosmos DB, Storage, Redis, Service Bus), a dev/test cost model, and
data-safety rules for a healthcare setting (synthetic data only,
PHI-safe telemetry, secrets through Key Vault). All inputs are demo
data — no real Azure subscription, cluster, or resource is contacted,
and no production Azure experience is claimed.
"""

MIN_AKS_VERSION = (1, 28)
MAX_UPGRADE_SKEW = 2
MIN_NODE_COUNT = 2
MIN_NODE_ZONES = 2
REQUIRED_TAGS = ("owner", "environment", "cost-center")


def _check(name, ok, detail):
    return {"name": name, "status": "pass" if ok else "fail", "detail": detail}


def _version_tuple(version):
    parts = str(version).split(".")
    return tuple(int(p) for p in parts[:2])


def check_aks_cluster(cfg):
    """Validate an AKS cluster config dict."""
    checks = []
    version = _version_tuple(cfg.get("version", "0.0"))
    checks.append(_check(
        "aks-version-supported",
        version >= MIN_AKS_VERSION,
        f"AKS version {cfg.get('version')} "
        f"(minimum {'.'.join(str(p) for p in MIN_AKS_VERSION)})",
    ))
    checks.append(_check(
        "aks-private-api",
        not cfg.get("public_api_access", True),
        "cluster API is private"
        if not cfg.get("public_api_access", True)
        else "cluster API is exposed publicly",
    ))
    checks.append(_check(
        "aks-workload-identity",
        bool(cfg.get("workload_identity")),
        "workload identity enabled for pod identities"
        if cfg.get("workload_identity")
        else "workload identity is off; pods cannot use managed identities",
    ))
    checks.append(_check(
        "aks-network-policy",
        bool(cfg.get("network_policy")),
        "network policy enforced on the cluster"
        if cfg.get("network_policy")
        else "no network policy on the cluster",
    ))
    pools = cfg.get("node_pools", [])
    zones = {zone for pool in pools for zone in pool.get("zones", [])}
    checks.append(_check(
        "aks-multi-zone-nodes",
        len(zones) >= MIN_NODE_ZONES,
        f"node pools span {len(zones)} zone(s) (minimum {MIN_NODE_ZONES})",
    ))
    min_size = min((p.get("min_size", 0) for p in pools), default=0)
    checks.append(_check(
        "aks-node-pool-size",
        bool(pools) and min_size >= MIN_NODE_COUNT,
        f"smallest node pool min size is {min_size} (minimum {MIN_NODE_COUNT})",
    ))
    checks.append(_check(
        "aks-autoscaling",
        all(p.get("autoscaling") for p in pools) if pools else False,
        "autoscaling on every node pool"
        if pools and all(p.get("autoscaling") for p in pools)
        else "at least one node pool has autoscaling off",
    ))
    node_version = _version_tuple(cfg.get("node_pool_version", cfg.get("version", "0.0")))
    skew = version[1] - node_version[1] if version[0] == node_version[0] else 99
    checks.append(_check(
        "aks-upgrade-skew",
        0 <= skew <= MAX_UPGRADE_SKEW,
        f"node pool version trails the control plane by {skew} minor version(s) "
        f"(maximum {MAX_UPGRADE_SKEW})",
    ))
    return checks


def check_key_vault(cfg):
    """Validate a Key Vault config dict."""
    checks = []
    checks.append(_check(
        "keyvault-rbac",
        bool(cfg.get("rbac_authorization")),
        "RBAC authorization on the vault"
        if cfg.get("rbac_authorization")
        else "vault uses access policies instead of RBAC",
    ))
    checks.append(_check(
        "keyvault-purge-protection",
        bool(cfg.get("purge_protection")),
        "purge protection on"
        if cfg.get("purge_protection")
        else "purge protection is off; deleted secrets can be lost",
    ))
    checks.append(_check(
        "keyvault-private-endpoint",
        bool(cfg.get("private_endpoint")),
        "vault reachable only through a private endpoint"
        if cfg.get("private_endpoint")
        else "vault has no private endpoint",
    ))
    checks.append(_check(
        "keyvault-network-deny",
        cfg.get("default_network_action") == "Deny",
        "vault network default action is Deny"
        if cfg.get("default_network_action") == "Deny"
        else f"vault network default action is {cfg.get('default_network_action')}",
    ))
    return checks


def check_container_registry(cfg):
    """Validate a Container Registry config dict."""
    checks = []
    checks.append(_check(
        "acr-admin-disabled",
        not cfg.get("admin_user_enabled", True),
        "registry admin user disabled; pulls use managed identity"
        if not cfg.get("admin_user_enabled", True)
        else "registry admin user is enabled",
    ))
    checks.append(_check(
        "acr-private-endpoint",
        bool(cfg.get("private_endpoint")),
        "registry reachable only through a private endpoint"
        if cfg.get("private_endpoint")
        else "registry has no private endpoint",
    ))
    checks.append(_check(
        "acr-sku-supports-private-endpoint",
        cfg.get("sku") == "Premium",
        f"registry SKU is {cfg.get('sku')} (Premium is required for private endpoints)",
    ))
    return checks


def check_cost_model(cfg):
    """Validate a dev/test monthly cost model dict.

    cfg: {"resources": [{"name": str, "monthly_usd": number}, ...],
          "budget_alert_usd": number, "environment": "dev"|"test"|"prod"}
    """
    checks = []
    resources = cfg.get("resources", [])
    total = sum(r.get("monthly_usd", 0) for r in resources)
    checks.append(_check(
        "cost-resources-listed",
        bool(resources),
        f"{len(resources)} costed resource(s), ${total:.2f}/month total"
        if resources else "no resources in the cost model",
    ))
    budget = cfg.get("budget_alert_usd")
    checks.append(_check(
        "cost-budget-alert-set",
        budget is not None and budget > 0,
        f"budget alert at ${budget}/month"
        if budget else "no monthly budget alert set",
    ))
    checks.append(_check(
        "cost-within-budget",
        budget is None or total <= budget,
        f"modelled spend ${total:.2f} is within the ${budget} budget"
        if budget is not None
        else "no budget to compare against",
    ))
    checks.append(_check(
        "cost-no-unpriced-resource",
        all(r.get("monthly_usd", 0) > 0 for r in resources),
        "every resource carries a monthly cost"
        if resources and all(r.get("monthly_usd", 0) > 0 for r in resources)
        else "at least one resource has no monthly cost",
    ))
    return checks


def check_data_safety(cfg):
    """Validate healthcare data-safety rules for dev/test environments."""
    checks = []
    checks.append(_check(
        "data-synthetic-only",
        cfg.get("data_class") == "synthetic",
        "dev/test environments hold synthetic data only"
        if cfg.get("data_class") == "synthetic"
        else f"dev/test data class is {cfg.get('data_class')}; patient data must never leave production",
    ))
    checks.append(_check(
        "telemetry-phi-safe",
        bool(cfg.get("phi_safe_telemetry")),
        "telemetry carries no PHI"
        if cfg.get("phi_safe_telemetry")
        else "telemetry is not marked PHI-safe",
    ))
    checks.append(_check(
        "secrets-via-keyvault",
        cfg.get("secrets_source") == "key-vault",
        "secrets come from Key Vault"
        if cfg.get("secrets_source") == "key-vault"
        else f"secrets come from {cfg.get('secrets_source')}, not Key Vault",
    ))
    checks.append(_check(
        "audit-logging-on",
        bool(cfg.get("audit_logging")),
        "audit logging on for the platform"
        if cfg.get("audit_logging")
        else "audit logging is off",
    ))
    return checks


def check_tenancy(cfg):
    """Validate pooled multi-tenant vs dedicated single-tenant setup."""
    checks = []
    mode = cfg.get("mode")
    checks.append(_check(
        "tenancy-mode-known",
        mode in ("pooled", "dedicated"),
        f"tenancy mode is {mode}"
        if mode in ("pooled", "dedicated")
        else f"unknown tenancy mode: {mode}",
    ))
    if mode == "pooled":
        checks.append(_check(
            "tenancy-pooled-isolation",
            bool(cfg.get("namespace_isolation")),
            "pooled tenants isolated by namespace and network policy"
            if cfg.get("namespace_isolation")
            else "pooled tenants lack namespace isolation",
        ))
    if mode == "dedicated":
        checks.append(_check(
            "tenancy-dedicated-resources",
            bool(cfg.get("dedicated_cluster")),
            "dedicated tenant runs on its own cluster"
            if cfg.get("dedicated_cluster")
            else "dedicated tenant has no dedicated cluster",
        ))
    return checks


def check_platform(cfg):
    """Run every Azure platform check over a full config dict."""
    checks = []
    checks.extend(check_aks_cluster(cfg.get("aks", {})))
    checks.extend(check_key_vault(cfg.get("key_vault", {})))
    checks.extend(check_container_registry(cfg.get("container_registry", {})))
    checks.extend(check_cost_model(cfg.get("cost_model", {})))
    checks.extend(check_data_safety(cfg.get("data_safety", {})))
    checks.extend(check_tenancy(cfg.get("tenancy", {})))
    return checks


def demo_config():
    """A passing synthetic config for the demo platform."""
    return {
        "aks": {
            "version": "1.31",
            "node_pool_version": "1.30",
            "public_api_access": False,
            "workload_identity": True,
            "network_policy": True,
            "node_pools": [
                {"name": "system", "zones": ["1", "2", "3"],
                 "min_size": 2, "autoscaling": True},
            ],
        },
        "key_vault": {
            "rbac_authorization": True,
            "purge_protection": True,
            "private_endpoint": True,
            "default_network_action": "Deny",
        },
        "container_registry": {
            "admin_user_enabled": False,
            "private_endpoint": True,
            "sku": "Premium",
        },
        "cost_model": {
            "environment": "dev",
            "resources": [
                {"name": "aks", "monthly_usd": 292.00},
                {"name": "key-vault", "monthly_usd": 3.60},
                {"name": "container-registry", "monthly_usd": 50.00},
                {"name": "storage", "monthly_usd": 23.00},
                {"name": "redis", "monthly_usd": 40.00},
                {"name": "service-bus", "monthly_usd": 10.00},
                {"name": "cosmos-db", "monthly_usd": 24.00},
                {"name": "log-analytics", "monthly_usd": 46.00},
            ],
            "budget_alert_usd": 600,
        },
        "data_safety": {
            "data_class": "synthetic",
            "phi_safe_telemetry": True,
            "secrets_source": "key-vault",
            "audit_logging": True,
        },
        "tenancy": {
            "mode": "pooled",
            "namespace_isolation": True,
        },
    }


def platform_report(cfg):
    """One-line summary of the full Azure platform check."""
    checks = check_platform(cfg)
    passed = sum(1 for c in checks if c["status"] == "pass")
    failures = [c for c in checks if c["status"] != "pass"]
    lines = [f"{passed}/{len(checks)} Azure platform checks passed"]
    for failure in failures:
        lines.append(f"FAIL {failure['name']}: {failure['detail']}")
    return "\n".join(lines)


if __name__ == "__main__":
    print(platform_report(demo_config()))
