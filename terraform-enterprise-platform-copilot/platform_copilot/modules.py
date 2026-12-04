"""Terraform module registry: reusable enterprise modules for AWS services.

Each module is a versioned, parameterized definition. ``render_plan`` turns
a module + inputs into a plain-dict plan (the shape a Terraform plan would
describe) so policies and the copilot can work on it without a real
Terraform binary or AWS account.
"""

from __future__ import annotations

import copy

# Required tags every resource must carry (enterprise governance).
REQUIRED_TAGS = ("owner", "cost-center", "environment")

# Regions the enterprise allows workloads in (AWS + Azure).
ALLOWED_REGIONS = ("us-east-1", "us-east-2", "us-west-2", "eastus", "centralus")

# Monthly cost cap (USD) enforced by a Sentinel-style policy.
MONTHLY_COST_CAP_USD = 5000


class ModuleError(ValueError):
    """Raised when a module or an input is unknown or invalid."""


# Catalog of reusable modules. ``defaults`` are the safe enterprise
# defaults; ``inputs`` lists the inputs a caller may override. ``cloud``
# names the provider the module provisions on; ``services`` lists the
# services it manages. ``aws_services`` is kept on the AWS modules for
# backward compatibility with plans rendered before the multi-cloud update.
MODULES = {
    "vpc": {
        "description": "Private VPC with public and private subnets across two AZs.",
        "version": "3.2.0",
        "cloud": "aws",
        "services": ["vpc", "subnet", "nat-gateway", "route-table"],
        "aws_services": ["vpc", "subnet", "nat-gateway", "route-table"],
        "inputs": {"cidr_block": "10.0.0.0/16", "az_count": 2, "enable_flow_logs": True},
        "estimated_monthly_usd": 120,
    },
    "s3-private-bucket": {
        "description": "Private S3 bucket with encryption, versioning and blocked public access.",
        "version": "2.7.1",
        "cloud": "aws",
        "services": ["s3"],
        "aws_services": ["s3"],
        "inputs": {
            "bucket_name": "enterprise-data",
            "versioning": True,
            "encryption": "AES256",
            "block_public_access": True,
        },
        "estimated_monthly_usd": 45,
    },
    "eks-cluster": {
        "description": "Managed EKS cluster with a private node group and IRSA roles.",
        "version": "4.1.0",
        "cloud": "aws",
        "services": ["eks", "iam", "ec2"],
        "aws_services": ["eks", "iam", "ec2"],
        "inputs": {"cluster_name": "platform", "node_count": 3, "instance_type": "t3.large"},
        "estimated_monthly_usd": 620,
    },
    "rds-postgres": {
        "description": "Encrypted RDS PostgreSQL instance with automated backups.",
        "version": "2.4.0",
        "cloud": "aws",
        "services": ["rds", "kms"],
        "aws_services": ["rds", "kms"],
        "inputs": {
            "engine_version": "15.4",
            "instance_class": "db.t3.medium",
            "storage_encrypted": True,
            "backup_retention_days": 7,
        },
        "estimated_monthly_usd": 180,
    },
    "lambda-service": {
        "description": "Lambda function behind API Gateway with least-privilege IAM role.",
        "version": "1.9.2",
        "cloud": "aws",
        "services": ["lambda", "apigateway", "iam", "cloudwatch"],
        "aws_services": ["lambda", "apigateway", "iam", "cloudwatch"],
        "inputs": {"runtime": "python3.12", "memory_mb": 512, "timeout_seconds": 30},
        "estimated_monthly_usd": 25,
    },
    "azure-vnet": {
        "description": "Azure virtual network in a resource group, with private subnets and private endpoints.",
        "version": "1.3.0",
        "cloud": "azure",
        "services": ["resource-group", "virtual-network", "subnet", "private-endpoint"],
        "inputs": {
            "resource_group": "platform-rg",
            "address_space": "10.1.0.0/16",
            "subnet_count": 2,
            "private_endpoints": True,
        },
        "estimated_monthly_usd": 95,
    },
    "datadog-monitor": {
        "description": "Datadog monitor with an alert threshold, a notification channel and a dashboard.",
        "version": "1.1.0",
        "cloud": "datadog",
        "services": ["monitor", "dashboard", "log-pipeline"],
        "inputs": {
            "monitor_name": "platform-error-rate",
            "metric": "error.rate",
            "threshold": 5,
            "evaluation_window_minutes": 5,
            "notify_channel": "pagerduty:platform-oncall",
            "dashboard_enabled": True,
        },
        "estimated_monthly_usd": 30,
    },
}


def list_modules():
    """Return the module names in the registry, sorted."""
    return sorted(MODULES)


def get_module(name):
    """Return a deep copy of a module definition, or raise ModuleError."""
    if name not in MODULES:
        raise ModuleError(f"unknown module: {name!r}")
    return copy.deepcopy(MODULES[name])


def render_plan(module_name, inputs=None, tags=None, region="us-east-1"):
    """Render a plan dict for ``module_name`` with the given inputs.

    Unknown inputs are rejected so a typo cannot silently ship. Tags are
    merged with the enterprise defaults; missing required tags are left
    missing on purpose so the policy engine can flag them.
    """
    module = get_module(module_name)
    merged = dict(module["inputs"])
    for key, value in (inputs or {}).items():
        if key not in merged:
            raise ModuleError(f"unknown input {key!r} for module {module_name!r}")
        merged[key] = value
    plan_tags = {"environment": "dev", "owner": "platform-team", "cost-center": "eng-100"}
    plan_tags.update(tags or {})
    plan = {
        "module": module_name,
        "version": module["version"],
        "cloud": module.get("cloud", "aws"),
        "services": list(module["services"]),
        "region": region,
        "inputs": merged,
        "tags": plan_tags,
        "estimated_monthly_usd": module["estimated_monthly_usd"],
    }
    if "aws_services" in module:
        plan["aws_services"] = list(module["aws_services"])
    return plan
