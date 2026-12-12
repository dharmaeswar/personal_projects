"""Developer-platform controls for exposing payment validation as an API.

Added Dec 12, 2026 for the Visa Sr. SW Engineer (Full Stack) role
(REF089040W, Austin TX): the JD asks for secure, well-documented REST
APIs for internal and external developer clients, API security (API
keys, token lifecycle, rate limiting, secure secret handling), and
agentic-AI guardrails with evaluation testing. This module models those
controls in front of the existing validator:

- ``ApiKeyStore`` issues keys shown once; only a SHA-256 hash is kept,
  with scopes, expiry, and revocation (token lifecycle).
- ``RateLimiter`` enforces a per-key sliding-window limit.
- ``ToolCallGuard`` checks agent tool calls against an allowlist with
  required scopes, payload-size caps, and prompt-injection patterns.
- ``DeveloperGateway`` composes auth -> scope -> rate limit -> guard ->
  handler, writing an audit entry for every decision.
- ``evaluate_guard`` runs labelled cases through the guard and reports
  pass/fail counts, the evaluation-harness shape for AI features.

Synthetic data only; no network, no real credentials, stdlib only.
The clock is injectable so tests are deterministic.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from dataclasses import dataclass, field

_INJECTION_PATTERNS = (
    re.compile(r"ignore (all )?(previous|prior|above) instructions", re.I),
    re.compile(r"reveal (your )?(system prompt|api key|secret)", re.I),
    re.compile(r"you are now (a|an|in) ", re.I),
)
_SECRET_SHAPE = re.compile(r"(sk-[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16})")


class GatewayError(Exception):
    """Base error carrying an HTTP-style status for API responses."""

    status = 400


class AuthError(GatewayError):
    status = 401


class ScopeError(GatewayError):
    status = 403


class RateLimitError(GatewayError):
    status = 429

    def __init__(self, retry_after_seconds: float):
        super().__init__("rate limit exceeded")
        self.retry_after_seconds = retry_after_seconds


class GuardError(GatewayError):
    status = 422


@dataclass
class _KeyRecord:
    key_id: str
    digest: str
    scopes: frozenset
    expires_at: float | None
    revoked: bool = False


@dataclass(frozen=True)
class IssuedKey:
    key_id: str
    secret: str  # shown once at issuance; never stored


class ApiKeyStore:
    """Issues and verifies API keys; stores only SHA-256 digests."""

    def __init__(self, clock=time.time):
        self._clock = clock
        self._records: dict[str, _KeyRecord] = {}

    def issue(self, scopes, ttl_seconds: float | None = None) -> IssuedKey:
        if not scopes:
            raise ValueError("at least one scope is required")
        key_id = "key_" + secrets.token_hex(6)
        secret = "vsk_" + secrets.token_urlsafe(24)
        expires = None if ttl_seconds is None else self._clock() + ttl_seconds
        self._records[key_id] = _KeyRecord(
            key_id=key_id,
            digest=hashlib.sha256(secret.encode()).hexdigest(),
            scopes=frozenset(scopes),
            expires_at=expires,
        )
        return IssuedKey(key_id=key_id, secret=secret)

    def verify(self, key_id: str, secret: str) -> frozenset:
        record = self._records.get(key_id)
        if record is None or record.revoked:
            raise AuthError("unknown or revoked API key")
        if record.expires_at is not None and self._clock() >= record.expires_at:
            raise AuthError("expired API key")
        digest = hashlib.sha256(secret.encode()).hexdigest()
        if not hmac.compare_digest(digest, record.digest):
            raise AuthError("invalid API key secret")
        return record.scopes

    def revoke(self, key_id: str) -> None:
        record = self._records.get(key_id)
        if record is None:
            raise AuthError("unknown API key")
        record.revoked = True

    def stored_digest(self, key_id: str) -> str:
        return self._records[key_id].digest


class RateLimiter:
    """Per-key sliding-window limiter with an injectable clock."""

    def __init__(self, limit: int, window_seconds: float, clock=time.time):
        if limit < 1 or window_seconds <= 0:
            raise ValueError("limit and window must be positive")
        self.limit = limit
        self.window = window_seconds
        self._clock = clock
        self._hits: dict[str, list[float]] = {}

    def check(self, key_id: str) -> None:
        now = self._clock()
        hits = [t for t in self._hits.get(key_id, []) if now - t < self.window]
        if len(hits) >= self.limit:
            self._hits[key_id] = hits
            raise RateLimitError(retry_after_seconds=self.window - (now - hits[0]))
        hits.append(now)
        self._hits[key_id] = hits


@dataclass(frozen=True)
class ToolSpec:
    name: str
    required_scope: str
    max_payload_chars: int = 4000


class ToolCallGuard:
    """Allowlist + scope + payload checks for agent tool calls."""

    def __init__(self, tools):
        self._tools = {t.name: t for t in tools}

    def check(self, tool_name: str, arguments: str, scopes) -> None:
        spec = self._tools.get(tool_name)
        if spec is None:
            raise GuardError(f"tool not allowlisted: {tool_name}")
        if spec.required_scope not in scopes:
            raise ScopeError(f"missing scope: {spec.required_scope}")
        if len(arguments) > spec.max_payload_chars:
            raise GuardError("tool arguments exceed size cap")
        for pattern in _INJECTION_PATTERNS:
            if pattern.search(arguments):
                raise GuardError("prompt-injection pattern in tool arguments")
        if _SECRET_SHAPE.search(arguments):
            raise GuardError("secret-shaped string in tool arguments")


@dataclass
class AuditEntry:
    key_id: str
    tool_name: str
    decision: str  # allowed | auth_failed | scope_denied | throttled | blocked
    detail: str = ""


@dataclass
class DeveloperGateway:
    """Auth -> rate limit -> guard -> handler, with a full audit trail."""

    keys: ApiKeyStore
    limiter: RateLimiter
    guard: ToolCallGuard
    audit: list = field(default_factory=list)

    def call(self, key_id: str, secret: str, tool_name: str,
             arguments: str, handler):
        try:
            scopes = self.keys.verify(key_id, secret)
        except AuthError as exc:
            self.audit.append(AuditEntry(key_id, tool_name, "auth_failed", str(exc)))
            raise
        try:
            self.limiter.check(key_id)
        except RateLimitError as exc:
            self.audit.append(AuditEntry(key_id, tool_name, "throttled", str(exc)))
            raise
        try:
            self.guard.check(tool_name, arguments, scopes)
        except ScopeError as exc:
            self.audit.append(AuditEntry(key_id, tool_name, "scope_denied", str(exc)))
            raise
        except GuardError as exc:
            self.audit.append(AuditEntry(key_id, tool_name, "blocked", str(exc)))
            raise
        result = handler(arguments)
        self.audit.append(AuditEntry(key_id, tool_name, "allowed"))
        return result


def evaluate_guard(guard: ToolCallGuard, cases) -> dict:
    """Run labelled (tool, arguments, scopes, should_allow) cases.

    Returns counts so a regression in guard behaviour shows up as a
    failing evaluation, the same shape used for AI-feature evals.
    """
    passed = failed = 0
    failures = []
    for tool_name, arguments, scopes, should_allow in cases:
        try:
            guard.check(tool_name, arguments, scopes)
            allowed = True
        except GatewayError:
            allowed = False
        if allowed == should_allow:
            passed += 1
        else:
            failed += 1
            failures.append(tool_name)
    return {"passed": passed, "failed": failed, "failures": failures}
