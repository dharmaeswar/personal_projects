"""Connectivity diagnostics for external-system integrations.

Models, in memory and with synthetic data only, the checks a connectivity
platform runs before a connector talks to a customer system: endpoint
validation, TLS certificate trust (expiry, hostname, trusted issuer),
proxy routing, network access controls (host allowlist), authentication
scope checks, and failure classification with a plain remediation hint.

No network call is made and no real certificate, proxy, or credential is
used. This is project-level modelling of HTTP/TLS/proxy concepts, not a
claim of production network-security experience.
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urlparse


@dataclass(frozen=True)
class Certificate:
    """A synthetic TLS certificate presented by an endpoint."""

    hostname: str
    issuer: str
    not_after: datetime  # timezone-aware


@dataclass(frozen=True)
class Endpoint:
    url: str
    certificate: Certificate | None = None
    proxy_url: str | None = None


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str


@dataclass
class Diagnosis:
    endpoint: str
    checks: list[CheckResult] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(c.ok for c in self.checks)

    @property
    def failures(self) -> list[CheckResult]:
        return [c for c in self.checks if not c.ok]

    def summary(self) -> str:
        if self.ok:
            return f"{self.endpoint}: all connectivity checks passed"
        first = self.failures[0]
        return f"{self.endpoint}: {first.name} failed - {first.detail}"


def _host_matches(pattern: str, host: str) -> bool:
    return fnmatch.fnmatchcase(host.lower(), pattern.lower())


def diagnose(
    endpoint: Endpoint,
    *,
    allowed_hosts: list[str],
    trusted_issuers: set[str],
    granted_scopes: set[str],
    required_scopes: set[str],
    now: datetime | None = None,
) -> Diagnosis:
    """Run every connectivity check; never short-circuit, so a user sees
    all problems at once instead of fixing them one round-trip at a time."""
    now = now or datetime.now(timezone.utc)
    result = Diagnosis(endpoint=endpoint.url)
    parsed = urlparse(endpoint.url)
    host = parsed.hostname or ""

    # 1. Endpoint shape: HTTPS only for data integrations.
    if parsed.scheme != "https" or not host:
        result.checks.append(CheckResult(
            "endpoint", False,
            "endpoint must be an https URL with a hostname; "
            "plain http would expose credentials and data"))
    else:
        result.checks.append(CheckResult("endpoint", True, f"https host {host}"))

    # 2. Network access controls: host must be on the allowlist.
    if host and any(_host_matches(p, host) for p in allowed_hosts):
        result.checks.append(CheckResult("network_access", True, "host allowlisted"))
    else:
        result.checks.append(CheckResult(
            "network_access", False,
            f"host {host or '?'} is not on the network allowlist; "
            "request an egress rule before retrying"))

    # 3. TLS trust: certificate present, hostname matches, issuer trusted,
    #    not expired.
    cert = endpoint.certificate
    if cert is None:
        result.checks.append(CheckResult(
            "tls", False, "no certificate presented; cannot verify endpoint identity"))
    elif not _host_matches(cert.hostname, host):
        result.checks.append(CheckResult(
            "tls", False,
            f"certificate is for {cert.hostname}, not {host}; "
            "possible misconfiguration or interception - do not bypass"))
    elif cert.issuer not in trusted_issuers:
        result.checks.append(CheckResult(
            "tls", False,
            f"issuer {cert.issuer!r} is not in the trust store; "
            "add the customer CA explicitly instead of disabling verification"))
    elif cert.not_after <= now:
        result.checks.append(CheckResult(
            "tls", False,
            f"certificate expired at {cert.not_after.isoformat()}; "
            "ask the system owner to renew it"))
    else:
        result.checks.append(CheckResult(
            "tls", True, f"trusted issuer {cert.issuer}, valid to {cert.not_after.date()}"))

    # 4. Proxy routing, when configured.
    if endpoint.proxy_url:
        proxy = urlparse(endpoint.proxy_url)
        if proxy.scheme in ("http", "https") and proxy.hostname:
            result.checks.append(CheckResult(
                "proxy", True, f"routed via proxy {proxy.hostname}"))
        else:
            result.checks.append(CheckResult(
                "proxy", False, "proxy URL must be http(s) with a hostname"))
    else:
        result.checks.append(CheckResult("proxy", True, "direct connection"))

    # 5. Authentication / authorization scopes.
    missing = required_scopes - granted_scopes
    if missing:
        result.checks.append(CheckResult(
            "auth", False,
            f"missing scopes {sorted(missing)}; grant least-privilege "
            "scopes for this connector only"))
    else:
        result.checks.append(CheckResult(
            "auth", True, f"scopes {sorted(required_scopes)} granted"))

    return result


# Failure classification for errors observed at runtime, so support gets a
# category and a next step instead of a raw stack trace.
_CLASSIFICATIONS = [
    ("certificate", "tls", "check certificate expiry, hostname and trust store"),
    ("ssl", "tls", "check certificate expiry, hostname and trust store"),
    ("proxy", "proxy", "verify proxy host, port and allowlist entry"),
    ("401", "auth", "credential rejected; rotate the stored credential"),
    ("403", "auth", "authenticated but not authorized; check scopes/policies"),
    ("timed out", "network", "check egress rules, proxy and endpoint reachability"),
    ("connection refused", "network", "endpoint down or port blocked by access controls"),
    ("name resolution", "dns", "hostname does not resolve; check DNS and spelling"),
]


def classify_failure(message: str) -> tuple[str, str]:
    lowered = message.lower()
    for needle, category, hint in _CLASSIFICATIONS:
        if needle in lowered:
            return category, hint
    return "unknown", "capture endpoint, timestamp and full error for escalation"


def retry_delay_seconds(attempt: int, *, base: float = 1.0, cap: float = 60.0) -> float:
    """Exponential backoff with a cap; attempt is 1-based. Auth and TLS
    failures are not retried by callers - only transient network ones."""
    if attempt < 1:
        raise ValueError("attempt must be >= 1")
    return min(cap, base * (2 ** (attempt - 1)))
