"""Azure module registry: reusable Terraform modules for Azure services.

Mirrors ``modules.py`` for the Azure side of the platform: AKS, Key Vault,
Service Bus, Storage, Redis, Container Registry and Azure Monitor. Each
module is a versioned, parameterized definition; ``render_azure_plan``
turns a module + inputs into a plain-dict plan (the shape a Terraform
plan would describe) so the Azure policy engine can work on it without
a real Terraform binary or Azure subscription.
"""

from __future__ import annotations

import copy

# Azure regions the enterprise allows workloads in.
ALLOWED_AZURE_LOCATIONS = ("eastus", "eastus2", "centralus")

# Monthly cost cap (USD) enforced by the Azure policy engine.
AZURE_MONTHLY_COST_CAP_USD = 5000

# Required tags every Azure resource must carry (enterprise governance).
AZURE_REQUIRED_TAGS = ("owner", "cost-center", "environment")


class AzureModuleError(ValueError):
    """Raised when an Azure module or an input is unknown or invalid."""


# Catalog of reusable Azure modules. ``defaults`` are the safe enterprise
# defaults; ``inputs`` lists the inputs a caller may override.
AZURE_MODULES = {
    "aks-cluster": {
        "description": "Managed AKS cluster with workload identity, network policy "
        "and a private node pool for dev/test environments.",
        "version": "2.3.0",
        "azure_services": ["aks", "vnet", "managed-identity"],
        "inputs": {
            "cluster_name": "platform-aks",
            "node_count": 3,
            "node_vm_size": "Standard_D4s_v5",
            "network_policy": "azure",
            "workload_identity_enabled": True,
            "private_cluster": True,
            "kubernetes_version": "1.30",
        },
        "estimated_monthly_usd": 540,
    },
    "key-vault": {
        "description": "Azure Key Vault with RBAC authorization, purge protection "
        "and a private endpoint; secrets are referenced by workloads, never stored in code.",
        "version": "1.8.0",
        "azure_services": ["key-vault"],
        "inputs": {
            "vault_name": "platform-kv",
            "rbac_authorization_enabled": True,
            "purge_protection_enabled": True,
            "soft_delete_retention_days": 90,
            "private_endpoint_enabled": True,
            "network_default_action": "Deny",
        },
        "estimated_monthly_usd": 15,
    },
    "service-bus": {
        "description": "Service Bus namespace and queue with zone redundancy and "
        "TLS-only, managed-identity access for the application.",
        "version": "1.5.0",
        "azure_services": ["service-bus"],
        "inputs": {
            "namespace_name": "platform-sb",
            "sku": "Standard",
            "queue_name": "work-items",
            "max_delivery_count": 5,
            "requires_duplicate_detection": True,
        },
        "estimated_monthly_usd": 40,
    },
    "storage-account": {
        "description": "Storage account for blobs with encryption, TLS 1.2 minimum, "
        "no public blob access and a private endpoint.",
        "version": "1.6.0",
        "azure_services": ["storage"],
        "inputs": {
            "account_name": "platformstore",
            "account_tier": "Standard",
            "min_tls_version": "TLS1_2",
            "allow_blob_public_access": False,
            "private_endpoint_enabled": True,
            "soft_delete_retention_days": 14,
        },
        "estimated_monthly_usd": 30,
    },
    "redis-cache": {
        "description": "Azure Cache for Redis with TLS-only access, non-SSL port "
        "disabled and a private endpoint for the application tier.",
        "version": "1.4.0",
        "azure_services": ["redis"],
        "inputs": {
            "cache_name": "platform-redis",
            "sku_name": "Standard",
            "family": "C",
            "capacity": 1,
            "enable_non_ssl_port": False,
            "minimum_tls_version": "1.2",
            "private_endpoint_enabled": True,
        },
        "estimated_monthly_usd": 55,
    },
    "container-registry": {
        "description": "Azure Container Registry holding hardened images with admin "
        "user disabled, content trust on and geo-replication off for dev/test.",
        "version": "1.3.0",
        "azure_services": ["container-registry"],
        "inputs": {
            "registry_name": "platformacr",
            "sku": "Standard",
            "admin_enabled": False,
            "trust_policy_enabled": True,
            "quarantine_policy_enabled": True,
            "anonymous_pull_enabled": False,
        },
        "estimated_monthly_usd": 25,
    },
    "azure-monitor": {
        "description": "Azure Monitor workspace: Log Analytics, Application Insights "
        "and alert rules with SLO definitions for the application.",
        "version": "1.2.0",
        "azure_services": ["log-analytics", "application-insights", "monitor"],
        "inputs": {
            "workspace_name": "platform-law",
            "retention_in_days": 30,
            "application_insights_enabled": True,
            "alert_rules": ["high-error-rate", "p95-latency", "pod-restarts"],
            "slo_availability_target": 99.9,
        },
        "estimated_monthly_usd": 60,
    },
    "app-service": {
        "description": "Azure App Service PaaS plan for .NET and Angular apps: "
        "deployment slots for blue/green releases, health check, always-on "
        "and a private endpoint so the app is reachable only inside the VNet.",
        "version": "1.0.0",
        "azure_services": ["app-service", "app-service-plan"],
        "inputs": {
            "app_name": "clinical-trials-web",
            "runtime": "dotnet",
            "plan_sku": "P1v3",
            "always_on": True,
            "health_check_path": "/health",
            "deployment_slots": ["staging"],
            "private_endpoint_enabled": True,
            "minimum_tls_version": "1.2",
        },
        "estimated_monthly_usd": 80,
    },
}


def list_azure_modules():
    """Return the Azure module names in the registry, sorted."""
    return sorted(AZURE_MODULES)


def get_azure_module(name):
    """Return a deep copy of an Azure module definition, or raise AzureModuleError."""
    if name not in AZURE_MODULES:
        raise AzureModuleError(f"unknown Azure module: {name!r}")
    return copy.deepcopy(AZURE_MODULES[name])


def render_azure_plan(module_name, inputs=None, tags=None, location="eastus"):
    """Render a plan dict for ``module_name`` with the given inputs.

    Unknown inputs are rejected so a typo cannot silently ship. Tags are
    merged with the enterprise defaults; missing required tags are left
    missing on purpose so the policy engine can flag them.
    """
    module = get_azure_module(module_name)
    merged = dict(module["inputs"])
    for key, value in (inputs or {}).items():
        if key not in merged:
            raise AzureModuleError(f"unknown input {key!r} for module {module_name!r}")
        merged[key] = value
    plan_tags = {"environment": "dev", "owner": "platform-team", "cost-center": "eng-100"}
    plan_tags.update(tags or {})
    return {
        "module": module_name,
        "version": module["version"],
        "azure_services": list(module["azure_services"]),
        "location": location,
        "inputs": merged,
        "tags": plan_tags,
        "estimated_monthly_usd": module["estimated_monthly_usd"],
    }
