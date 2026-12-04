"""Sentinel-style policy engine: governance guardrails over a plan.

Each policy is a small function returning a list of violations. A plan
passes only when every policy returns no violations. Policies cover the
same ground as the JD's Sentinel work: security, compliance, cost
optimization and governance. Seven policies are registered: the original
six plus a monitor-notification guardrail for Datadog monitors.
"""

from __future__ import annotations

from .modules import ALLOWED_REGIONS, MONTHLY_COST_CAP_USD, REQUIRED_TAGS

# Inputs that must never be public or unencrypted, by module.
ENCRYPTION_INPUTS = {
    "s3-private-bucket": ("encryption",),
    "rds-postgres": ("storage_encrypted",),
}


def policy_required_tags(plan):
    """Every plan must carry all required tags."""
    missing = [tag for tag in REQUIRED_TAGS if not plan["tags"].get(tag)]
    if missing:
        return [f"missing required tags: {', '.join(missing)}"]
    return []


def policy_allowed_region(plan):
    """Workloads may only run in approved regions."""
    if plan["region"] not in ALLOWED_REGIONS:
        return [f"region {plan['region']!r} is not in the approved list {list(ALLOWED_REGIONS)}"]
    return []


def policy_no_public_access(plan):
    """S3 buckets must block public access."""
    if plan["module"] == "s3-private-bucket" and not plan["inputs"].get("block_public_access"):
        return ["s3 bucket allows public access: block_public_access must be true"]
    return []


def policy_encryption_at_rest(plan):
    """Storage modules must encrypt data at rest."""
    violations = []
    for key in ENCRYPTION_INPUTS.get(plan["module"], ()):
        if not plan["inputs"].get(key):
            violations.append(f"encryption at rest disabled: {key} must be set")
    return violations


def policy_cost_cap(plan):
    """A single module must stay under the monthly cost cap."""
    cost = plan["estimated_monthly_usd"]
    if cost > MONTHLY_COST_CAP_USD:
        return [f"estimated cost ${cost}/month exceeds the ${MONTHLY_COST_CAP_USD} cap"]
    return []


def policy_backup_retention(plan):
    """Databases must keep at least 7 days of backups."""
    if plan["module"] == "rds-postgres":
        days = plan["inputs"].get("backup_retention_days", 0)
        if days < 7:
            return [f"backup retention {days} days is below the 7-day minimum"]
    return []


def policy_monitor_notification(plan):
    """A Datadog monitor must page someone: a notify channel is required."""
    if plan["module"] == "datadog-monitor":
        channel = plan["inputs"].get("notify_channel", "")
        if not channel:
            return ["datadog monitor has no notify_channel: an alert must page someone"]
    return []


POLICIES = {
    "required-tags": policy_required_tags,
    "allowed-region": policy_allowed_region,
    "no-public-access": policy_no_public_access,
    "encryption-at-rest": policy_encryption_at_rest,
    "cost-cap": policy_cost_cap,
    "backup-retention": policy_backup_retention,
    "monitor-notification": policy_monitor_notification,
}


def evaluate(plan, policy_names=None):
    """Evaluate ``plan`` against the named policies (all, by default).

    Returns a dict: {"passed": bool, "violations": [{"policy": ..., "message": ...}]}.
    """
    names = policy_names if policy_names is not None else sorted(POLICIES)
    violations = []
    for name in names:
        if name not in POLICIES:
            raise ValueError(f"unknown policy: {name!r}")
        for message in POLICIES[name](plan):
            violations.append({"policy": name, "message": message})
    return {"passed": not violations, "violations": violations}
