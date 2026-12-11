"""Internal-developer-platform paved-road onboarding checks (synthetic).

Models the self-serve onboarding gate of an application platform that
deploys stateless web services, functions and scheduled jobs: a team
submits a service spec, and the platform validates namespace RBAC,
ingress + certificate, event triggers, GitOps manifest location,
observability wiring and secret references before anything deploys.
No Kubernetes cluster, AWS account or Git host is contacted.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

ALLOWED_TRIGGERS = {"http", "sqs", "sns", "schedule"}
ALLOWED_ROLES = {"viewer", "deployer", "namespace-admin"}
FORBIDDEN_ROLES = {"cluster-admin", "admin", "*"}
HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")
NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,62}$")


@dataclass
class ServiceSpec:
    name: str
    team: str
    namespace: str
    image: str
    triggers: list = field(default_factory=lambda: ["http"])
    rbac: dict = field(default_factory=dict)          # principal -> role
    ingress_host: str = ""
    ingress_visibility: str = "private"               # private | public
    cert_days_to_expiry: int = 90
    gitops_path: str = ""
    regions: list = field(default_factory=lambda: ["us-west-2"])
    metrics: bool = True
    traces: bool = True
    logs: bool = True
    secret_refs: list = field(default_factory=list)   # vault:// refs only
    replicas: int = 2
    health_path: str = "/health"
    oncall: str = ""


def validate(spec: ServiceSpec) -> dict:
    """Return {'ok': bool, 'errors': [...], 'warnings': [...], 'score': int}."""
    errors, warnings = [], []
    if not NAME_RE.match(spec.name or ""):
        errors.append("name must be kebab-case")
    if not spec.team:
        errors.append("owning team is required")
    if spec.namespace != f"{spec.team}-{spec.name}" and not spec.namespace.startswith(spec.team + "-"):
        errors.append("namespace must be team-owned (start with '<team>-')")
    if ":" not in spec.image or spec.image.endswith(":latest"):
        errors.append("image must carry a pinned tag, not latest")
    bad_triggers = set(spec.triggers) - ALLOWED_TRIGGERS
    if bad_triggers or not spec.triggers:
        errors.append(f"triggers must be a non-empty subset of {sorted(ALLOWED_TRIGGERS)}")
    if not spec.rbac:
        errors.append("namespace RBAC bindings are required")
    for principal, role in spec.rbac.items():
        if role in FORBIDDEN_ROLES:
            errors.append(f"RBAC for {principal}: cluster-wide role {role!r} is not allowed")
        elif role not in ALLOWED_ROLES:
            errors.append(f"RBAC for {principal}: unknown role {role!r}")
    if "http" in spec.triggers:
        if not HOST_RE.match(spec.ingress_host or ""):
            errors.append("http services need a valid ingress host")
        if spec.ingress_visibility not in ("private", "public"):
            errors.append("ingress visibility must be private or public")
        if spec.cert_days_to_expiry < 14:
            errors.append("ingress certificate expires in under 14 days")
        elif spec.cert_days_to_expiry < 30:
            warnings.append("ingress certificate expires in under 30 days; rotate soon")
    if not spec.gitops_path.endswith(".yaml") and not spec.gitops_path.endswith(".yml"):
        errors.append("GitOps manifest path (.yaml) is required for self-serve deploys")
    if not spec.regions:
        errors.append("at least one deploy region is required")
    elif len(spec.regions) == 1:
        warnings.append("single-region deploy; no regional failover")
    for signal, on in (("metrics", spec.metrics), ("traces", spec.traces), ("logs", spec.logs)):
        if not on:
            errors.append(f"observability: {signal} must be enabled before onboarding")
    for ref in spec.secret_refs:
        if not ref.startswith("vault://"):
            errors.append(f"secret {ref!r} must be a vault:// reference, never plaintext")
    if spec.replicas < 2:
        warnings.append("replicas < 2; a single pod is a single point of failure")
    if not spec.health_path.startswith("/"):
        errors.append("health_path must start with /")
    if not spec.oncall:
        errors.append("an on-call owner is required before production onboarding")
    checks = 14
    score = max(0, round(100 * (checks - len(errors)) / checks) - 5 * len(warnings))
    return {"ok": not errors, "errors": errors, "warnings": warnings, "score": score}


def onboard(specs) -> dict:
    """Validate a batch; return per-service results plus a fleet summary."""
    results = {s.name: validate(s) for s in specs}
    ready = [n for n, r in results.items() if r["ok"]]
    return {"results": results, "ready": ready,
            "blocked": [n for n in results if n not in ready],
            "ready_ratio": round(len(ready) / len(specs), 3) if specs else 0.0}


def _demo():
    good = ServiceSpec(
        name="checkout-api", team="commerce", namespace="commerce-checkout-api",
        image="registry.example/checkout-api:1.4.2", triggers=["http", "sqs"],
        rbac={"commerce-devs": "deployer", "commerce-leads": "namespace-admin"},
        ingress_host="checkout.internal.example.com",
        gitops_path="apps/commerce/checkout-api.yaml",
        regions=["us-west-2", "us-east-1"], secret_refs=["vault://commerce/checkout/db"],
        oncall="commerce-oncall")
    bad = ServiceSpec(
        name="Bad_Name", team="commerce", namespace="kube-system",
        image="registry.example/bad:latest", triggers=["http", "ftp"],
        rbac={"everyone": "cluster-admin"}, ingress_host="not a host",
        cert_days_to_expiry=3, gitops_path="", metrics=False,
        secret_refs=["hunter2"], replicas=1)
    report = onboard([good, bad])
    for name, r in report["results"].items():
        print(name, "READY" if r["ok"] else "BLOCKED", "score", r["score"])
        for e in r["errors"]:
            print("  error:", e)
        for w in r["warnings"]:
            print("  warning:", w)
    print("ready_ratio", report["ready_ratio"])


if __name__ == "__main__":
    _demo()
