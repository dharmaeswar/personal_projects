"""Security framework: credential vault with redacted logging, per-connector
scopes, and an audit trail. Secrets are never printed or stored in config.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field


def redact(secret: str) -> str:
    """Show only the last 4 chars of a secret, for logs and diagnostics."""
    if len(secret) <= 4:
        return "****"
    return "****" + secret[-4:]


@dataclass
class AuditEntry:
    action: str
    connector: str
    actor: str
    detail: str = ""


class CredentialVault:
    """In-memory vault: secrets live under a ref, never in connector config."""

    def __init__(self):
        self._secrets: dict[str, str] = {}
        self.audit: list[AuditEntry] = []

    def store(self, ref: str, secret: str, actor: str = "system") -> None:
        self._secrets[ref] = secret
        self.audit.append(AuditEntry("store", ref, actor, redact(secret)))

    def fetch(self, ref: str, actor: str) -> str:
        if ref not in self._secrets:
            raise KeyError(f"no credential stored under ref {ref!r}")
        self.audit.append(AuditEntry("fetch", ref, actor, redact(self._secrets[ref])))
        return self._secrets[ref]

    def rotate(self, ref: str, new_secret: str, actor: str = "system") -> None:
        if ref not in self._secrets:
            raise KeyError(f"no credential stored under ref {ref!r}")
        self._secrets[ref] = new_secret
        self.audit.append(AuditEntry("rotate", ref, actor, redact(new_secret)))

    def fingerprint(self, ref: str) -> str:
        """A hash of the secret, so configs can pin a credential version."""
        return hashlib.sha256(self._secrets[ref].encode()).hexdigest()[:12]


class ScopeChecker:
    """Per-connector permission scopes: read, write, writeback, admin."""

    def __init__(self):
        self._scopes: dict[str, set[str]] = {}

    def grant(self, connector: str, *scopes: str) -> None:
        self._scopes.setdefault(connector, set()).update(scopes)

    def check(self, connector: str, scope: str) -> bool:
        return scope in self._scopes.get(connector, set())

    def require(self, connector: str, scope: str) -> None:
        if not self.check(connector, scope):
            raise PermissionError(
                f"connector {connector!r} lacks scope {scope!r}"
            )
