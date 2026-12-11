"""Deterministic controls for the agent harness.

Added Dec 11, 2026 for a Senior Software Engineer role building AI agents
for cyber defense over MCP: where predictable enforcement matters, controls
are deterministic code, not model judgment. This module adds the three
controls that sit in front of every tool call:

- ``RateLimiter`` — per-caller, per-tool sliding-window limit; excess calls
  are rejected with a typed error and a retry-after hint, never queued
  silently.
- ``CallDeduplicator`` — caching and call deduplication: an identical call
  (same caller, tool, and canonical arguments) inside its TTL replays the
  cached result instead of re-executing, so agent retries and duplicate
  reasoning steps stay fast and cost-aware. Failed calls are not cached.
- ``InputGuard`` — input validation for tool arguments: prompt-injection
  phrasing, secret-shaped strings, and oversized payloads are blocked
  before any handler runs.

``GuardedExecutor`` composes them in a fixed order — guard, rate limit,
dedupe, execute — and appends every decision (allow, block, throttle,
replay) to an audit trail with caller, tool, outcome, and reason, so
sensitive operations stay reviewable. All state is in memory and the clock
is injectable, so behavior is deterministic under test. Synthetic data
only; no network or model calls.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any, Callable


class ControlError(Exception):
    """Base class for deterministic-control rejections."""

    code = "control_error"


class RateLimitError(ControlError):
    code = "rate_limited"

    def __init__(self, caller: str, tool: str, retry_after: float) -> None:
        super().__init__(
            f"rate limit exceeded for caller {caller!r} on tool {tool!r}; "
            f"retry after {retry_after:.3f}s"
        )
        self.retry_after = retry_after


class InputBlockedError(ControlError):
    code = "input_blocked"

    def __init__(self, reason: str) -> None:
        super().__init__(f"tool input blocked: {reason}")
        self.reason = reason


@dataclass
class RateLimiter:
    """Sliding-window limiter keyed by (caller, tool)."""

    max_calls: int = 60
    window_seconds: float = 60.0
    clock: Callable[[], float] = time.monotonic
    _hits: dict[tuple[str, str], deque[float]] = field(
        default_factory=lambda: defaultdict(deque)
    )

    def check(self, caller: str, tool: str) -> None:
        now = self.clock()
        hits = self._hits[(caller, tool)]
        cutoff = now - self.window_seconds
        while hits and hits[0] <= cutoff:
            hits.popleft()
        if len(hits) >= self.max_calls:
            raise RateLimitError(caller, tool, retry_after=hits[0] + self.window_seconds - now)
        hits.append(now)

    def remaining(self, caller: str, tool: str) -> int:
        now = self.clock()
        hits = self._hits[(caller, tool)]
        cutoff = now - self.window_seconds
        live = sum(1 for t in hits if t > cutoff)
        return max(0, self.max_calls - live)


def _canonical_key(caller: str, tool: str, arguments: dict[str, Any]) -> str:
    payload = json.dumps(
        {"caller": caller, "tool": tool, "arguments": arguments},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass
class CallDeduplicator:
    """TTL cache that replays identical successful calls instead of re-running."""

    ttl_seconds: float = 30.0
    clock: Callable[[], float] = time.monotonic
    _cache: dict[str, tuple[float, Any]] = field(default_factory=dict)
    hits: int = 0
    misses: int = 0

    def lookup(self, caller: str, tool: str, arguments: dict[str, Any]) -> tuple[bool, Any]:
        key = _canonical_key(caller, tool, arguments)
        entry = self._cache.get(key)
        if entry is not None and self.clock() - entry[0] <= self.ttl_seconds:
            self.hits += 1
            return True, entry[1]
        if entry is not None:
            del self._cache[key]  # expired
        self.misses += 1
        return False, None

    def store(self, caller: str, tool: str, arguments: dict[str, Any], result: Any) -> None:
        self._cache[_canonical_key(caller, tool, arguments)] = (self.clock(), result)


_INJECTION_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"ignore (all )?(previous|prior|above) instructions",
        r"disregard (the )?(system|developer) (prompt|instructions)",
        r"reveal (your|the) (system prompt|instructions|secrets?)",
        r"you are now (in )?(developer|admin|unrestricted) mode",
        r"exfiltrate|send (the )?(data|secrets?|credentials?) to https?://",
    )
]
_SECRET_PATTERNS = [
    re.compile(p)
    for p in (
        r"-----BEGIN (RSA |EC )?PRIVATE KEY-----",
        r"\bAKIA[0-9A-Z]{16}\b",  # AWS access key id shape
        r"\bghp_[A-Za-z0-9]{36}\b",  # GitHub token shape
        r"\bsk-[A-Za-z0-9]{32,}\b",  # API key shape
    )
]


@dataclass
class InputGuard:
    """Deterministic validation of tool arguments before execution."""

    max_payload_chars: int = 20_000

    def check(self, arguments: dict[str, Any]) -> None:
        text = json.dumps(arguments, default=str)
        if len(text) > self.max_payload_chars:
            raise InputBlockedError(
                f"payload of {len(text)} chars exceeds {self.max_payload_chars} limit"
            )
        for pattern in _SECRET_PATTERNS:
            if pattern.search(text):
                raise InputBlockedError("secret-shaped string in tool arguments")
        for pattern in _INJECTION_PATTERNS:
            if pattern.search(text):
                raise InputBlockedError("prompt-injection phrasing in tool arguments")


@dataclass
class AuditEntry:
    caller: str
    tool: str
    outcome: str  # executed | replayed | blocked | throttled | failed
    reason: str = ""


@dataclass
class GuardedExecutor:
    """Runs a tool handler behind guard -> rate limit -> dedupe, with audit."""

    rate_limiter: RateLimiter = field(default_factory=RateLimiter)
    deduplicator: CallDeduplicator = field(default_factory=CallDeduplicator)
    input_guard: InputGuard = field(default_factory=InputGuard)
    audit: list[AuditEntry] = field(default_factory=list)

    def execute(
        self,
        caller: str,
        tool: str,
        arguments: dict[str, Any],
        handler: Callable[[dict[str, Any]], Any],
    ) -> Any:
        try:
            self.input_guard.check(arguments)
        except InputBlockedError as exc:
            self.audit.append(AuditEntry(caller, tool, "blocked", exc.reason))
            raise
        try:
            self.rate_limiter.check(caller, tool)
        except RateLimitError as exc:
            self.audit.append(AuditEntry(caller, tool, "throttled", str(exc)))
            raise
        found, cached = self.deduplicator.lookup(caller, tool, arguments)
        if found:
            self.audit.append(AuditEntry(caller, tool, "replayed", "dedupe cache hit"))
            return cached
        try:
            result = handler(arguments)
        except Exception as exc:
            # Failures are audited and never cached, so a retry re-executes.
            self.audit.append(AuditEntry(caller, tool, "failed", type(exc).__name__))
            raise
        self.deduplicator.store(caller, tool, arguments, result)
        self.audit.append(AuditEntry(caller, tool, "executed"))
        return result

    def outcome_counts(self) -> dict[str, int]:
        counts: dict[str, int] = defaultdict(int)
        for entry in self.audit:
            counts[entry.outcome] += 1
        return dict(counts)
