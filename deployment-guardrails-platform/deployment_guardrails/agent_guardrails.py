"""Agent-change guardrails, sandbox sessions, and a consent gate.

Added for a platform-engineering role where AI coding agents write
most of the code: writing code is fast, so review, testing,
verification and deployment become the bottleneck. This module models
the guardrails that let engineers and their agents ship quickly and
safely, plus two platform duties that sit next to CI/CD:

1. ``evaluate_change`` -- checks an agent-authored change before it
   may merge: diff-size budget, protected paths (infra, auth, child
   data) need a human approver, test files must accompany source
   changes, no secret-shaped strings in the diff, and CI must be
   green. Every failure is listed, never just the first.
2. ``SandboxPool`` -- short-lived, isolated sandbox sessions so many
   engineers/agents can run worktrees in parallel: per-owner quota,
   TTL expiry, and deterministic reaping of expired sessions.
3. ``ConsentGate`` -- access to a child's session data is allowed
   only when a parent consent record covers the requested purpose;
   every decision (allow or deny) lands in an audit list. Deny by
   default: no consent record means no access.

All data is synthetic and local.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_DIFF_LINES = 800
PROTECTED_PREFIXES = ("terraform/", "infra/", "auth/", "child_data/", ".github/workflows/")
SECRET_PATTERNS = (
    re.compile(r"AKIA[0-9A-Z]{16}"),                      # AWS access key id
    re.compile(r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----"),
    re.compile(r"(?i)(api[_-]?key|secret|password)\s*=\s*['\"][^'\"]{8,}['\"]"),
)


@dataclass
class ChangeRequest:
    author: str
    author_is_agent: bool
    files_changed: list[str]
    lines_added: int
    lines_deleted: int
    ci_green: bool
    human_approvals: list[str] = field(default_factory=list)
    diff_text: str = ""


@dataclass
class GuardrailResult:
    allowed: bool
    failures: list[str]


def evaluate_change(change: ChangeRequest) -> GuardrailResult:
    """Run every merge guardrail over an agent/human change."""
    failures: list[str] = []
    total = change.lines_added + change.lines_deleted
    if total > MAX_DIFF_LINES:
        failures.append(
            f"diff_too_large: {total} lines over the {MAX_DIFF_LINES}-line budget; split the change"
        )
    protected = [f for f in change.files_changed if f.startswith(PROTECTED_PREFIXES)]
    if protected and not change.human_approvals:
        failures.append(
            f"protected_paths: {sorted(protected)} need a named human approver"
        )
    source = [f for f in change.files_changed
              if f.endswith(".py") and not f.startswith("tests/") and "test_" not in f]
    tests = [f for f in change.files_changed if "test" in f]
    if source and not tests:
        failures.append("tests_missing: source changes must ship with test changes")
    for pattern in SECRET_PATTERNS:
        if pattern.search(change.diff_text):
            failures.append("secret_in_diff: secret-shaped string found; rotate and remove it")
            break
    if not change.ci_green:
        failures.append("ci_red: CI must be green before merge")
    if change.author_is_agent and change.author in change.human_approvals:
        failures.append("self_approval: an agent change cannot be approved by its own author")
    return GuardrailResult(allowed=not failures, failures=failures)


@dataclass
class SandboxSession:
    session_id: str
    owner: str
    created_at: int          # simulated clock, seconds
    ttl_seconds: int

    def expired(self, now: int) -> bool:
        return now >= self.created_at + self.ttl_seconds


class SandboxPool:
    """Parallel isolated sandbox sessions with quota and TTL reaping."""

    def __init__(self, max_per_owner: int = 4, default_ttl: int = 3600):
        self.max_per_owner = max_per_owner
        self.default_ttl = default_ttl
        self._sessions: dict[str, SandboxSession] = {}
        self._counter = 0

    def acquire(self, owner: str, now: int, ttl_seconds: int | None = None) -> SandboxSession:
        self.reap(now)
        owned = [s for s in self._sessions.values() if s.owner == owner]
        if len(owned) >= self.max_per_owner:
            raise RuntimeError(f"quota: {owner} already holds {len(owned)} sandboxes")
        self._counter += 1
        session = SandboxSession(
            session_id=f"sbx-{self._counter:04d}",
            owner=owner,
            created_at=now,
            ttl_seconds=ttl_seconds if ttl_seconds is not None else self.default_ttl,
        )
        self._sessions[session.session_id] = session
        return session

    def release(self, session_id: str) -> bool:
        return self._sessions.pop(session_id, None) is not None

    def reap(self, now: int) -> list[str]:
        expired = sorted(sid for sid, s in self._sessions.items() if s.expired(now))
        for sid in expired:
            del self._sessions[sid]
        return expired

    def active(self, owner: str | None = None) -> list[SandboxSession]:
        sessions = sorted(self._sessions.values(), key=lambda s: s.session_id)
        return [s for s in sessions if owner is None or s.owner == owner]


@dataclass
class ConsentRecord:
    child_id: str
    purposes: set[str]       # e.g. {"research", "product_analytics"}
    revoked: bool = False


class ConsentGate:
    """Deny-by-default access to child session data, fully audited."""

    def __init__(self, records: list[ConsentRecord]):
        self._records = {r.child_id: r for r in records}
        self.audit: list[dict] = []

    def check(self, child_id: str, purpose: str, requester: str) -> bool:
        record = self._records.get(child_id)
        if record is None:
            allowed, reason = False, "no_consent_record"
        elif record.revoked:
            allowed, reason = False, "consent_revoked"
        elif purpose not in record.purposes:
            allowed, reason = False, "purpose_not_consented"
        else:
            allowed, reason = True, "consented"
        self.audit.append({
            "child_id": child_id, "purpose": purpose,
            "requester": requester, "allowed": allowed, "reason": reason,
        })
        return allowed

    def revoke(self, child_id: str) -> None:
        if child_id in self._records:
            self._records[child_id].revoked = True
