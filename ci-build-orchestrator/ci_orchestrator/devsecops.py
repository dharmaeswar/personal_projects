"""DevSecOps layer for the CI platform: security gates, policy-as-code,
reusable pipeline templates (paved roads), and an MCP-style capability
registry with usage telemetry.

Everything is deterministic and local: secret scanning is pattern
matching over supplied text, vulnerability checks run against a small
seeded advisory table supplied by the caller, and the capability
registry is in-memory. Findings never echo a secret back — excerpts
are masked.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Patterns for secrets that must never reach a build log or config.
# The AWS example key AKIAIOSFODNN7EXAMPLE is the documented example
# value from AWS docs, not a real credential.
SECRET_PATTERNS = (
    ("aws-access-key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("github-token", re.compile(r"ghp_[A-Za-z0-9]{36}")),
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("password-assignment", re.compile(r"(?i)(?:password|passwd|pwd)\s*[:=]\s*\S+")),
    ("api-key-assignment", re.compile(r"(?i)(?:api[_-]?key|api[_-]?token|access[_-]?token)\s*[:=]\s*\S+")),
)

# Seeded advisory table: package -> {version -> (severity, advisory id)}.
# A real platform would query a vulnerability database; here the caller
# supplies (or the demo seeds) the advisories so results are reproducible.
KNOWN_VULNS = {
    "requests": {"2.28.0": ("high", "CVE-2023-32681")},
    "urllib3": {"1.26.5": ("critical", "CVE-2023-43804")},
    "pyyaml": {"5.3.1": ("high", "CVE-2020-14343")},
    "django": {"3.2.0": ("medium", "CVE-2021-33203")},
}


def _masked(match_text: str) -> str:
    """Mask a matched secret: first 4 chars, then asterisks."""
    return match_text[:4] + "*" * max(4, len(match_text) - 4)


def scan_secrets(text: str) -> list:
    """Scan text for hard-coded secrets. Returns findings; the secret
    itself is never returned, only a masked excerpt."""
    findings = []
    for kind, pattern in SECRET_PATTERNS:
        for match in pattern.finditer(text or ""):
            findings.append(
                {
                    "type": "secret",
                    "kind": kind,
                    "severity": "critical",
                    "excerpt": _masked(match.group(0)),
                }
            )
    return findings


def check_dependencies(deps: dict, advisories: dict | None = None) -> list:
    """Check pinned dependencies against the advisory table.
    deps is {package: version}. Returns one finding per vulnerable pin."""
    table = advisories if advisories is not None else KNOWN_VULNS
    findings = []
    for package, version in (deps or {}).items():
        hit = table.get(package, {}).get(version)
        if hit:
            severity, advisory = hit
            findings.append(
                {
                    "type": "vulnerability",
                    "package": package,
                    "version": version,
                    "severity": severity,
                    "advisory": advisory,
                }
            )
    return findings


@dataclass
class PipelineTemplate:
    """A reusable pipeline template (a paved road): the ordered stages a
    service pipeline must contain, and the step kinds each stage maps to."""
    name: str
    stages: list  # ordered list of (stage, required step kind)
    description: str = ""


TEMPLATES = {
    "python-service": PipelineTemplate(
        name="python-service",
        stages=[
            ("lint", "lint"),
            ("test", "test"),
            ("security-scan", "scan"),
            ("package", "package"),
        ],
        description="Lint, test, security scan, then package a Python service.",
    ),
    "node-web": PipelineTemplate(
        name="node-web",
        stages=[
            ("lint", "lint"),
            ("test", "test"),
            ("security-scan", "scan"),
            ("package", "package"),
        ],
        description="Lint, test, security scan, then package a Node web app.",
    ),
}


def check_template(graph, template_name: str) -> list:
    """Check a build graph against a named template. Returns violations:
    missing required stages, or stages out of order in the graph."""
    template = TEMPLATES.get(template_name)
    if template is None:
        return [{"type": "policy", "severity": "high",
                 "message": f"unknown template {template_name}"}]
    kinds_in_order = [graph.steps[n].kind for n in graph.order()]
    violations = []
    for stage, kind in template.stages:
        if kind not in kinds_in_order:
            violations.append(
                {
                    "type": "policy",
                    "severity": "high",
                    "message": f"template {template_name} requires a {stage} stage ({kind} step); none found",
                }
            )
    # Order: first occurrence of each required kind must follow template order.
    seen = []
    for kind in kinds_in_order:
        if kind not in seen:
            seen.append(kind)
    required = [kind for _, kind in template.stages]
    order = [k for k in seen if k in required]
    if order != required:
        violations.append(
            {
                "type": "policy",
                "severity": "medium",
                "message": f"template {template_name} stages out of order: got {order}, expected {required}",
            }
        )
    return violations


@dataclass
class Capability:
    name: str
    scopes: list
    owner: str


class CapabilityRegistry:
    """MCP-style capability registry: capabilities are registered with
    the scopes they need, callers are authorized by scope, and every
    use is counted for platform telemetry."""

    def __init__(self):
        self.capabilities: dict = {}
        self.usage: dict = {}

    def register(self, capability: Capability):
        if capability.name in self.capabilities:
            raise ValueError(f"capability {capability.name} already registered")
        self.capabilities[capability.name] = capability
        self.usage[capability.name] = {"allowed": 0, "denied": 0}

    def authorize(self, caller_scopes, capability_name: str) -> bool:
        """A caller may use a capability only when it holds every scope
        the capability requires. Unknown capabilities are denied."""
        cap = self.capabilities.get(capability_name)
        if cap is None:
            return False
        allowed = all(s in set(caller_scopes or []) for s in cap.scopes)
        self.usage[capability_name]["allowed" if allowed else "denied"] += 1
        return allowed

    def usage_summary(self) -> dict:
        return {
            name: dict(counts) for name, counts in self.usage.items()
        }


def evaluate_gates(secret_findings, vuln_findings, template_violations,
                   failed_steps) -> dict:
    """Evaluate the four security gates for a build. A build may deploy
    only when every blocking gate passes; warnings do not block."""
    gates = []
    secrets = [f for f in secret_findings if f["severity"] == "critical"]
    gates.append({
        "gate": "secrets",
        "verdict": "blocked" if secrets else "passed",
        "blocking": bool(secrets),
        "detail": f"{len(secrets)} hard-coded secret(s) found" if secrets else "no secrets found",
    })
    critical = [f for f in vuln_findings if f["severity"] == "critical"]
    high = [f for f in vuln_findings if f["severity"] == "high"]
    gates.append({
        "gate": "vulnerabilities",
        "verdict": "blocked" if critical else ("warning" if high else "passed"),
        "blocking": bool(critical),
        "detail": (
            f"{len(critical)} critical, {len(high)} high vulnerability(ies)"
            if (critical or high) else "no known vulnerabilities in pinned deps"
        ),
    })
    blocking_policy = [v for v in template_violations if v["severity"] == "high"]
    gates.append({
        "gate": "policy",
        "verdict": "blocked" if blocking_policy else "passed",
        "blocking": bool(blocking_policy),
        "detail": (
            f"{len(blocking_policy)} blocking template violation(s)"
            if blocking_policy else "pipeline matches its template"
        ),
    })
    gates.append({
        "gate": "tests",
        "verdict": "blocked" if failed_steps else "passed",
        "blocking": bool(failed_steps),
        "detail": f"{len(failed_steps)} failed step(s)" if failed_steps else "all steps passed",
    })
    return {
        "gates": gates,
        "deploy_allowed": not any(g["blocking"] for g in gates),
    }
