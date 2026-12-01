"""Infrastructure-as-Code validation.

Validates the Terraform and Kubernetes definitions that ship with this
project (terraform/main.tf, k8s/deployment.yaml, k8s/service.yaml) as
structured data: required resources, resource limits, readiness/liveness
probes, and sane replica counts. The validators work on plain dicts, so the
same checks run in CI without a live cloud account or cluster.
"""
from __future__ import annotations


def validate_terraform(config: dict) -> dict:
    """Validate a Terraform-style config dict (resources + variables)."""
    problems = []
    resources = config.get("resources", {})
    if not resources:
        problems.append("no resources defined")
    for name, res in resources.items():
        if "type" not in res:
            problems.append(f"resource {name!r} has no type")
        if res.get("type") == "aws_eks_cluster" and not res.get("version"):
            problems.append(f"EKS cluster {name!r} pins no Kubernetes version")
        if res.get("type") == "aws_s3_bucket" and not res.get("versioning"):
            problems.append(f"S3 bucket {name!r} has versioning disabled")
    variables = config.get("variables", {})
    for name, var in variables.items():
        if "default" not in var and "description" not in var:
            problems.append(f"variable {name!r} has neither default nor description")
    return {"valid": not problems, "problems": problems,
            "resource_count": len(resources)}


def validate_k8s_deployment(manifest: dict) -> dict:
    """Validate a Kubernetes Deployment manifest dict."""
    problems = []
    spec = manifest.get("spec", {})
    replicas = spec.get("replicas", 0)
    if replicas < 2:
        problems.append(f"replicas={replicas}: production serving needs at least 2")
    template = spec.get("template", {}).get("spec", {})
    containers = template.get("containers", [])
    if not containers:
        problems.append("no containers defined")
    for container in containers:
        name = container.get("name", "?")
        resources = container.get("resources", {})
        limits = resources.get("limits", {})
        if "cpu" not in limits or "memory" not in limits:
            problems.append(f"container {name!r} is missing cpu/memory limits")
        if "readinessProbe" not in container:
            problems.append(f"container {name!r} has no readinessProbe")
        if "livenessProbe" not in container:
            problems.append(f"container {name!r} has no livenessProbe")
        if container.get("image", "").endswith(":latest"):
            problems.append(f"container {name!r} uses the :latest image tag")
    return {"valid": not problems, "problems": problems,
            "replicas": replicas, "containers": len(containers)}


def validate_k8s_service(manifest: dict) -> dict:
    problems = []
    spec = manifest.get("spec", {})
    if spec.get("type") not in ("ClusterIP", "LoadBalancer", "NodePort"):
        problems.append(f"unknown service type {spec.get('type')!r}")
    ports = spec.get("ports", [])
    if not ports:
        problems.append("service exposes no ports")
    for port in ports:
        if "port" not in port or "targetPort" not in port:
            problems.append("service port is missing port/targetPort")
    return {"valid": not problems, "problems": problems}
