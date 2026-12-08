"""Deployment stage for the CI platform: IaC plan validation, artifact
promotion, cloud-target deploys, and incident automation.

Everything is local and deterministic: plans, scan results and target
health are supplied by the caller, and no cloud account, registry or
incident system is contacted. A deploy target (GKE, EKS) is a named
configuration behind one interface, so the same pipeline deploys a
microservice to any public cloud platform without cloud-specific code.
A failed deploy opens an incident record automatically; a plan blocked
at validation never reaches a target, so it opens none.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# Actions a Terraform-style plan can report for one resource.
PLAN_ACTIONS = ("create", "update", "delete", "replace", "no-op")


def validate_terraform_plan(plan, approved=False):
    """Validate an infrastructure-as-code plan before it applies.

    ``plan`` is a dict with a ``resource_changes`` list; each change is
    ``{"address": str, "action": str, "type": str, "protected": bool}``.
    A protected resource (a database, a state store) may only be
    deleted or replaced with explicit approval. Any other destructive
    change without approval is a warning, not a block, so a reviewer
    can still see it. Unknown actions are blocked: an unreadable plan
    never applies.

    Returns ``{"allowed": bool, "blocks": [...], "warnings": [...],
    "summary": {"create": n, "update": n, "delete": n, "replace": n}}``.
    """
    changes = plan.get("resource_changes", []) if isinstance(plan, dict) else []
    summary = {"create": 0, "update": 0, "delete": 0, "replace": 0}
    blocks, warnings = [], []
    for change in changes:
        address = change.get("address", "<unknown>")
        action = change.get("action")
        if action not in PLAN_ACTIONS:
            blocks.append(f"{address}: unknown plan action {action!r}")
            continue
        if action in summary:
            summary[action] += 1
        if action in ("delete", "replace"):
            if change.get("protected") and not approved:
                blocks.append(
                    f"{address}: {action} of protected resource needs approval"
                )
            elif not approved:
                warnings.append(f"{address}: {action} without approval")
    return {
        "allowed": not blocks,
        "blocks": blocks,
        "warnings": warnings,
        "summary": summary,
    }


@dataclass
class DeployTarget:
    """One cloud deploy target behind a single interface.

    ``platform`` is the display name (for example "Google Kubernetes
    Engine" or "Amazon Elastic Kubernetes Service"); ``healthy`` is
    supplied by the caller, since no real cluster is contacted.
    """

    name: str
    platform: str
    region: str
    cluster: str
    healthy: bool = True


def deploy_target(name, region, cluster, healthy=True):
    """Build a known deploy target: ``gke`` or ``eks``. Anything else
    raises ValueError — an unknown target never receives a deploy."""
    platforms = {
        "gke": "Google Kubernetes Engine",
        "eks": "Amazon Elastic Kubernetes Service",
    }
    if name not in platforms:
        raise ValueError(f"unknown deploy target {name!r}")
    return DeployTarget(
        name=name, platform=platforms[name], region=region,
        cluster=cluster, healthy=healthy,
    )


@dataclass
class ArtifactRegistry:
    """A small artifact registry (Artifactory-style): an image moves
    from one environment to the next only when its digest is pinned
    and its security scan passed. Every promotion is recorded."""

    promotions: list = field(default_factory=list)

    def promote(self, image, digest, scan, source_env, target_env):
        """Promote ``image`` from ``source_env`` to ``target_env``.

        ``scan`` is "passed" or "failed". Returns the promotion record;
        raises ValueError with the reason when promotion is refused.
        """
        if scan != "passed":
            raise ValueError(f"{image}: scan {scan!r}, promotion refused")
        if not digest.startswith("sha256:") or len(digest) < len("sha256:") + 8:
            raise ValueError(f"{image}: digest {digest!r} is not pinned")
        record = {
            "image": image,
            "digest": digest,
            "scan": scan,
            "from": source_env,
            "to": target_env,
        }
        self.promotions.append(record)
        return record


@dataclass
class IncidentTracker:
    """Incident automation: a failed deploy opens an incident with the
    service, the reason and an owner. IDs are sequential per tracker."""

    incidents: list = field(default_factory=list)

    def open(self, service, reason, owner="on-call"):
        incident = {
            "id": f"INC-{len(self.incidents) + 1:04d}",
            "service": service,
            "reason": reason,
            "owner": owner,
            "status": "open",
        }
        self.incidents.append(incident)
        return incident


def deploy_service(service, image, digest, scan, plan, target,
                   approved=False, registry=None, incidents=None):
    """Run the deploy stage for one microservice.

    Order: validate the IaC plan, promote the artifact, deploy to the
    target. A blocked plan or a refused promotion stops the deploy
    before anything reaches the target. A deploy to an unhealthy
    target fails and opens an incident automatically.

    Returns ``{"status": "deployed" | "blocked" | "failed", "service",
    "target", "reasons": [...], "promotion": record | None,
    "incident": record | None}``.
    """
    registry = registry if registry is not None else ArtifactRegistry()
    incidents = incidents if incidents is not None else IncidentTracker()
    plan_check = validate_terraform_plan(plan, approved=approved)
    if not plan_check["allowed"]:
        return {
            "status": "blocked",
            "service": service,
            "target": target.name,
            "reasons": plan_check["blocks"],
            "promotion": None,
            "incident": None,
        }
    try:
        promotion = registry.promote(
            image, digest, scan, "staging", "production"
        )
    except ValueError as exc:
        return {
            "status": "blocked",
            "service": service,
            "target": target.name,
            "reasons": [str(exc)],
            "promotion": None,
            "incident": None,
        }
    if not target.healthy:
        incident = incidents.open(
            service, f"deploy to {target.name} ({target.cluster}) failed: "
                     "target unhealthy"
        )
        return {
            "status": "failed",
            "service": service,
            "target": target.name,
            "reasons": [f"target {target.name} unhealthy"],
            "promotion": promotion,
            "incident": incident,
        }
    return {
        "status": "deployed",
        "service": service,
        "target": target.name,
        "reasons": [],
        "promotion": promotion,
        "incident": None,
    }
