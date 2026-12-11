"""Software supply-chain security scanner (added Dec 11, 2026).

Deterministic, offline stand-in for the Product Security automation
shape: given a dependency manifest (name, version, source, declared
hash, signature flag, license), it checks each entry against a small
synthetic known-vulnerability table, verifies the declared artifact
hash, flags unpinned / unsigned / non-registry dependencies, scores
risk per dependency, and emits a pass/fail report with a remediation
action per finding. No network, no real CVE feed, no real packages:
all data is synthetic, so every scan is reproducible.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

# Synthetic known-vulnerability table: package -> list of
# (affected version prefix, severity, advisory id). Invented ids.
KNOWN_VULNS = {
    "loglib": [("2.14", "critical", "SYN-2026-0001")],
    "jsonparser": [("1.2", "high", "SYN-2026-0002")],
    "httputil": [("0.9", "medium", "SYN-2026-0003")],
}

ALLOWED_LICENSES = {"MIT", "Apache-2.0", "BSD-3-Clause"}
TRUSTED_SOURCES = {"registry", "internal-mirror"}
SEVERITY_WEIGHT = {"critical": 40, "high": 25, "medium": 10, "low": 3}


@dataclass
class Dependency:
    name: str
    version: str
    source: str = "registry"
    declared_hash: str = ""
    artifact_bytes: bytes = b""
    signed: bool = True
    license: str = "MIT"
    pinned: bool = True


@dataclass
class Finding:
    package: str
    kind: str
    severity: str
    detail: str
    remediation: str


@dataclass
class ScanReport:
    findings: list = field(default_factory=list)
    risk_score: int = 0
    scanned: int = 0

    @property
    def passed(self) -> bool:
        return not any(f.severity in ("critical", "high") for f in self.findings)

    def by_severity(self, severity: str) -> list:
        return [f for f in self.findings if f.severity == severity]


def artifact_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def scan_dependencies(deps: list) -> ScanReport:
    """Scan a manifest; every rule is deterministic and explained."""
    report = ScanReport(scanned=len(deps))
    seen = set()
    for dep in deps:
        if dep.name in seen:
            report.findings.append(Finding(
                dep.name, "duplicate", "medium",
                f"{dep.name} appears more than once in the manifest",
                "deduplicate the manifest to one pinned version"))
        seen.add(dep.name)

        for prefix, severity, advisory in KNOWN_VULNS.get(dep.name, []):
            if dep.version.startswith(prefix):
                report.findings.append(Finding(
                    dep.name, "known-vulnerability", severity,
                    f"{dep.name} {dep.version} matches {advisory}",
                    f"upgrade {dep.name} past the {prefix}.x line"))

        if dep.declared_hash and dep.artifact_bytes:
            if artifact_hash(dep.artifact_bytes) != dep.declared_hash:
                report.findings.append(Finding(
                    dep.name, "hash-mismatch", "critical",
                    f"{dep.name} artifact hash does not match the lockfile",
                    "quarantine the artifact and re-fetch from the registry"))

        if not dep.signed:
            report.findings.append(Finding(
                dep.name, "unsigned", "high",
                f"{dep.name} {dep.version} has no cryptographic signature",
                "require a signed artifact before it enters the build"))

        if dep.source not in TRUSTED_SOURCES:
            report.findings.append(Finding(
                dep.name, "untrusted-source", "high",
                f"{dep.name} comes from untrusted source {dep.source!r}",
                "mirror it through the internal registry first"))

        if not dep.pinned:
            report.findings.append(Finding(
                dep.name, "unpinned", "medium",
                f"{dep.name} is not pinned to an exact version",
                "pin the exact version and record its hash in the lockfile"))

        if dep.license not in ALLOWED_LICENSES:
            report.findings.append(Finding(
                dep.name, "license", "low",
                f"{dep.name} license {dep.license} is not on the allowlist",
                "get a license review before shipping"))

    report.risk_score = min(
        100, sum(SEVERITY_WEIGHT[f.severity] for f in report.findings))
    return report


def demo_manifest() -> list:
    good = b"synthetic-artifact-bytes"
    return [
        Dependency("requestsx", "2.31.0", declared_hash=artifact_hash(good),
                   artifact_bytes=good),
        Dependency("loglib", "2.14.1"),
        Dependency("jsonparser", "1.2.0", signed=False),
        Dependency("httputil", "0.9.3", source="git-url", pinned=False),
        Dependency("copyleft-lib", "3.0.0", license="GPL-3.0"),
    ]


if __name__ == "__main__":
    report = scan_dependencies(demo_manifest())
    print(f"scanned={report.scanned} findings={len(report.findings)} "
          f"risk={report.risk_score} passed={report.passed}")
    for f in report.findings:
        print(f"[{f.severity}] {f.package}: {f.detail} -> {f.remediation}")
