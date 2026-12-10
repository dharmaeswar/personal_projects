"""Cloud application module registry, test plans, and deploy/debug lifecycle.

Added Dec 10, 2026 for the HPE Cloud Software Developer role (req 1216528):
develop and maintain cloud application modules per feature specifications
adhering to security policies, design test plans and automate test cases,
deploy code and debug issues.

Synthetic/local only: no cloud account is contacted and no real deployment
happens. The state machine models the workflow patterns the role describes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

ALLOWED_RUNTIMES = {"python", "java", "golang", "javascript"}
_NAME = re.compile(r"^[a-z][a-z0-9-]{2,40}$")
_SEMVER_TAG = re.compile(r"^\d+\.\d+\.\d+$")


@dataclass
class CloudModule:
    name: str
    runtime: str
    image_tag: str
    cpu_millicores: int
    memory_mb: int
    replicas: int = 2
    public_ingress: bool = False
    auth_required: bool = True
    secret_refs: tuple = ()          # vault references, never plaintext
    health_path: str = "/health"
    features: tuple = ()             # feature-spec identifiers implemented
    version: str = "0.1.0"
    state: str = "registered"        # registered->tested->deployed->debugging/rolled_back
    history: list = field(default_factory=list)


def validate_module(m: CloudModule) -> list:
    """Security-policy + spec checks. Returns plain-language violations."""
    v = []
    if not _NAME.match(m.name):
        v.append("name must be lowercase kebab-case, 3-41 chars")
    if m.runtime not in ALLOWED_RUNTIMES:
        v.append(f"runtime {m.runtime!r} not in {sorted(ALLOWED_RUNTIMES)}")
    if m.image_tag == "latest" or not _SEMVER_TAG.match(m.image_tag):
        v.append("image tag must be a pinned semver tag, never 'latest'")
    if not (100 <= m.cpu_millicores <= 4000):
        v.append("cpu_millicores must be within 100..4000")
    if not (128 <= m.memory_mb <= 8192):
        v.append("memory_mb must be within 128..8192")
    if m.replicas < 1:
        v.append("replicas must be at least 1")
    if m.public_ingress and not m.auth_required:
        v.append("public ingress requires authentication (security policy)")
    for ref in m.secret_refs:
        if not ref.startswith("vault://"):
            v.append(f"secret {ref!r} must be a vault:// reference, not plaintext")
    if not m.health_path.startswith("/"):
        v.append("health_path must start with '/'")
    if not m.features:
        v.append("module must declare at least one feature-spec id")
    return v


def build_test_plan(m: CloudModule) -> list:
    """Deterministic automated test cases derived from the feature spec."""
    cases = [
        {"id": f"{m.name}-health", "kind": "smoke",
         "check": f"GET {m.health_path} returns 200"},
        {"id": f"{m.name}-policy", "kind": "security",
         "check": "module passes security-policy validation"},
        {"id": f"{m.name}-limits", "kind": "config",
         "check": "cpu/memory limits are declared and in platform caps"},
    ]
    for feat in m.features:
        cases.append({"id": f"{m.name}-{feat}", "kind": "feature",
                      "check": f"feature {feat} behaves per specification"})
    if m.auth_required:
        cases.append({"id": f"{m.name}-auth", "kind": "security",
                      "check": "unauthenticated request is rejected with 401"})
    return cases


def run_test_plan(m: CloudModule, failing: tuple = ()) -> dict:
    """Execute the plan (local checks; `failing` simulates broken cases)."""
    cases = build_test_plan(m)
    results = []
    for c in cases:
        ok = c["id"] not in failing
        if c["kind"] in ("security", "config") and validate_module(m):
            ok = False
        results.append({**c, "passed": ok})
    passed = sum(r["passed"] for r in results)
    if passed == len(results) and m.state == "registered":
        m.state = "tested"
        m.history.append("test plan passed")
    return {"module": m.name, "total": len(results), "passed": passed,
            "failed": [r["id"] for r in results if not r["passed"]],
            "results": results}


def deploy(m: CloudModule) -> dict:
    """Deploy only a policy-clean, fully tested module."""
    violations = validate_module(m)
    if violations:
        return {"deployed": False, "reason": "policy violations", "violations": violations}
    if m.state != "tested":
        return {"deployed": False, "reason": f"module is {m.state}, not tested"}
    m.state = "deployed"
    m.history.append(f"deployed {m.version} x{m.replicas}")
    return {"deployed": True, "module": m.name, "version": m.version,
            "replicas": m.replicas}


def debug_issue(m: CloudModule, error_rate: float, threshold: float = 0.05) -> dict:
    """Triage a deployed module: healthy, watch, or roll back."""
    if m.state != "deployed":
        return {"action": "none", "reason": f"module is {m.state}, not deployed"}
    if error_rate > threshold:
        m.state = "rolled_back"
        m.history.append(f"rolled back at error_rate={error_rate:.3f}")
        return {"action": "rollback", "module": m.name,
                "reason": f"error rate {error_rate:.1%} over {threshold:.0%} threshold"}
    if error_rate > threshold / 2:
        m.history.append(f"watch at error_rate={error_rate:.3f}")
        return {"action": "watch", "module": m.name,
                "reason": "error rate elevated but under rollback threshold"}
    return {"action": "none", "module": m.name, "reason": "healthy"}


def module_report(modules) -> dict:
    by_state = {}
    for m in modules:
        by_state[m.state] = by_state.get(m.state, 0) + 1
    return {"total": len(modules), "by_state": by_state,
            "policy_clean": sum(1 for m in modules if not validate_module(m)),
            "modules": [{"name": m.name, "runtime": m.runtime, "state": m.state,
                         "version": m.version} for m in modules]}


def _demo():
    mods = [
        CloudModule("edge-telemetry-api", "python", "1.4.2", 500, 512,
                    secret_refs=("vault://edge/api-key",),
                    features=("ingest", "query")),
        CloudModule("device-provisioner", "java", "2.0.1", 1000, 1024,
                    features=("enroll", "rotate-cert")),
        CloudModule("bad-module", "python", "latest", 9000, 512,
                    public_ingress=True, auth_required=False),
    ]
    for m in mods:
        print(m.name, "violations:", validate_module(m) or "none")
        print(" ", run_test_plan(m)["passed"], "tests passed ->", deploy(m))
    print(debug_issue(mods[0], 0.01), debug_issue(mods[1], 0.09))
    print(module_report(mods))


if __name__ == "__main__":
    _demo()
