"""Pre-deploy validation for public-cloud infrastructure plans.

The Public Cloud side of platform engineering is not just rendering
Terraform: before a plan ships to AWS, GCP, Azure or Alibaba, it is
checked against the rules that keep a large distributed system up —
enough nodes to survive a failure, health checks on every service, a
rollback plan, multi-region coverage for critical services, and only
known, versioned modules from the registry.

This module validates a deployment plan (a plain dataclass, built from
a rendered plan) and returns a report: every check, whether it passed,
and what failed. A plan with any failure does not ship; warnings are
reported but do not block. All clouds, regions, modules and numbers
here are synthetic and local — no cloud account is contacted.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .azure_modules import list_azure_modules
from .modules import list_modules

ALLOWED_REGIONS = {
    "aws": {"us-east-1", "us-west-2", "eu-west-1"},
    "gcp": {"us-central1", "us-east1", "europe-west1"},
    "azure": {"eastus", "westus2", "westeurope"},
    "alibaba": {"us-east-1", "eu-central-1"},
}

MIN_NODES = 3
MIN_REPLICAS = 2


@dataclass
class DeploymentPlan:
    """One deployment to validate before it ships."""

    cloud: str
    region: str
    modules: tuple
    node_count: int
    replicas: int
    health_check: bool
    rollback_plan: bool
    critical: bool = False
    multi_region: bool = False


@dataclass
class CheckResult:
    """One validation check and its outcome."""

    name: str
    passed: bool
    detail: str
    blocking: bool = True


@dataclass
class ValidationReport:
    """The full outcome of validating one deployment plan."""

    checks: list

    @property
    def failures(self) -> list:
        """Blocking checks that failed — the plan does not ship."""
        return [c for c in self.checks if not c.passed and c.blocking]

    @property
    def warnings(self) -> list:
        """Non-blocking checks that failed — reported, not blocking."""
        return [c for c in self.checks if not c.passed and not c.blocking]

    @property
    def ships(self) -> bool:
        """True only when no blocking check failed."""
        return not self.failures


def validate_deployment(plan: DeploymentPlan) -> ValidationReport:
    """Run every pre-deploy check over ``plan`` and report the outcome."""
    checks = []
    known = (
        set(list_azure_modules())
        if plan.cloud == "azure"
        else set(list_modules())
    )
    unknown = [m for m in plan.modules if m not in known]
    checks.append(CheckResult(
        "known-modules",
        not unknown,
        "all modules are in the registry"
        if not unknown
        else f"unknown modules: {', '.join(unknown)}",
    ))
    allowed = ALLOWED_REGIONS.get(plan.cloud)
    checks.append(CheckResult(
        "allowed-region",
        allowed is not None and plan.region in allowed,
        f"region {plan.region} is allowed on {plan.cloud}"
        if allowed is not None and plan.region in allowed
        else f"region {plan.region} is not allowed on {plan.cloud}",
    ))
    checks.append(CheckResult(
        "min-nodes",
        plan.node_count >= MIN_NODES,
        f"{plan.node_count} nodes (minimum {MIN_NODES})",
    ))
    checks.append(CheckResult(
        "min-replicas",
        plan.replicas >= MIN_REPLICAS,
        f"{plan.replicas} replicas (minimum {MIN_REPLICAS})",
    ))
    checks.append(CheckResult(
        "health-check",
        plan.health_check,
        "health check configured"
        if plan.health_check
        else "no health check configured",
    ))
    checks.append(CheckResult(
        "rollback-plan",
        plan.rollback_plan,
        "rollback plan present"
        if plan.rollback_plan
        else "no rollback plan present",
    ))
    if plan.critical:
        checks.append(CheckResult(
            "multi-region",
            plan.multi_region,
            "multi-region coverage present"
            if plan.multi_region
            else "critical service without multi-region coverage",
        ))
    checks.append(CheckResult(
        "single-module-warning",
        len(plan.modules) > 1,
        "more than one module in the plan"
        if len(plan.modules) > 1
        else "single-module plan — confirm it is intentional",
        blocking=False,
    ))
    return ValidationReport(checks)


def validate_plan_dict(data: dict) -> ValidationReport:
    """Validate a plan given as a plain dict (e.g. from a rendered plan)."""
    plan = DeploymentPlan(
        cloud=data["cloud"],
        region=data["region"],
        modules=tuple(data.get("modules", ())),
        node_count=data.get("node_count", 0),
        replicas=data.get("replicas", 0),
        health_check=data.get("health_check", False),
        rollback_plan=data.get("rollback_plan", False),
        critical=data.get("critical", False),
        multi_region=data.get("multi_region", False),
    )
    return validate_deployment(plan)
