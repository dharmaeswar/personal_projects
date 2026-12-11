"""Configuration-drift detection and secure-delivery gate.

Added Dec 11, 2026 for a DevOps Engineer role (CI/CD pipelines,
infrastructure-as-code, Docker/Kubernetes, secret detection,
protected branches, merge-request controls, configuration drift,
rollback). Synthetic and local only: no cloud account, Git host, or
secrets manager is contacted, and no real credential is handled --
secret findings carry only a masked excerpt.

- ``detect_drift`` diffs a desired-state config (as declared in
  IaC / environment config) against the observed state, reporting
  added, removed, and changed keys with dotted paths. Keys whose
  names look secret-bearing are reported by path only, never value.
- ``scan_secrets`` flags likely secrets in pipeline/config text
  (cloud access keys, private-key headers, token/password
  assignments) with masked excerpts.
- ``check_branch_protection`` validates merge-request controls:
  protected default branch, at least one required approval, code
  owner review, required status checks, no force-push, and
  dismissal of stale approvals.
- ``delivery_gate`` combines drift, secret, and branch checks into
  one pass/block verdict with every blocking reason listed, so a
  release proceeds only when all three are clean (drift may be
  explicitly waived with a recorded reason, e.g. a planned change).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_SECRET_KEY_HINTS = ("secret", "password", "token", "api_key", "apikey",
                     "private_key", "credential")

_SECRET_PATTERNS = [
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("private_key_header", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("generic_assignment", re.compile(
        r"(?i)\b(?:password|passwd|api[_-]?key|secret|token)\s*[:=]\s*['\"]?([^\s'\"]{8,})")),
    ("bearer_token", re.compile(r"(?i)\bBearer\s+([A-Za-z0-9._\-]{16,})")),
]
_PLACEHOLDERS = {"changeme", "example", "placeholder", "redacted",
                 "vault:", "${", "{{", "env:", "os.environ"}


def _is_secret_key(path: str) -> bool:
    low = path.lower()
    return any(hint in low for hint in _SECRET_KEY_HINTS)


def _flatten(cfg, prefix=""):
    flat = {}
    if isinstance(cfg, dict):
        for key in sorted(cfg):
            path = f"{prefix}.{key}" if prefix else str(key)
            flat.update(_flatten(cfg[key], path))
    else:
        flat[prefix] = cfg
    return flat


@dataclass
class DriftReport:
    added: list = field(default_factory=list)    # in observed, not desired
    removed: list = field(default_factory=list)  # in desired, not observed
    changed: list = field(default_factory=list)  # dicts: path, desired, observed

    @property
    def has_drift(self) -> bool:
        return bool(self.added or self.removed or self.changed)

    def to_dict(self) -> dict:
        return {"added": self.added, "removed": self.removed,
                "changed": self.changed, "has_drift": self.has_drift}


def detect_drift(desired: dict, observed: dict) -> DriftReport:
    """Diff desired vs observed config; secret values never echoed."""
    want, have = _flatten(desired or {}), _flatten(observed or {})
    report = DriftReport(
        added=sorted(set(have) - set(want)),
        removed=sorted(set(want) - set(have)),
    )
    for path in sorted(set(want) & set(have)):
        if want[path] != have[path]:
            if _is_secret_key(path):
                report.changed.append({"path": path, "desired": "***",
                                       "observed": "***"})
            else:
                report.changed.append({"path": path, "desired": want[path],
                                       "observed": have[path]})
    return report


def _mask(value: str) -> str:
    return (value[:2] + "***" + value[-2:]) if len(value) > 6 else "***"


def scan_secrets(text: str) -> list:
    """Return findings [{kind, line, excerpt}] with masked excerpts."""
    findings = []
    for lineno, line in enumerate((text or "").splitlines(), start=1):
        for kind, pattern in _SECRET_PATTERNS:
            for match in pattern.finditer(line):
                value = match.group(1) if match.groups() else match.group(0)
                if any(p in value.lower() for p in _PLACEHOLDERS):
                    continue
                findings.append({"kind": kind, "line": lineno,
                                 "excerpt": _mask(value)})
    return findings


def check_branch_protection(policy: dict) -> list:
    """Return violations of merge-request / protected-branch controls."""
    p = policy or {}
    violations = []
    if not p.get("protected"):
        violations.append("default branch is not protected")
    if int(p.get("required_approvals", 0)) < 1:
        violations.append("no required merge-request approval")
    if not p.get("code_owner_review"):
        violations.append("code-owner review not required")
    if not p.get("required_status_checks"):
        violations.append("no required status checks (CI must pass)")
    if p.get("allow_force_push"):
        violations.append("force-push allowed on protected branch")
    if not p.get("dismiss_stale_approvals"):
        violations.append("stale approvals are not dismissed on new pushes")
    return violations


def delivery_gate(desired: dict, observed: dict, pipeline_text: str,
                  branch_policy: dict, drift_waiver: str = "") -> dict:
    """One verdict: release only if drift, secrets, branch controls pass."""
    drift = detect_drift(desired, observed)
    secrets = scan_secrets(pipeline_text)
    branch = check_branch_protection(branch_policy)
    reasons = []
    if drift.has_drift and not drift_waiver.strip():
        reasons.append("configuration drift detected (no waiver recorded)")
    if secrets:
        reasons.append(f"{len(secrets)} likely secret(s) in pipeline/config text")
    reasons.extend(branch)
    return {
        "verdict": "block" if reasons else "pass",
        "blocking_reasons": reasons,
        "drift": drift.to_dict(),
        "drift_waiver": drift_waiver.strip() or None,
        "secret_findings": secrets,
        "branch_violations": branch,
    }
