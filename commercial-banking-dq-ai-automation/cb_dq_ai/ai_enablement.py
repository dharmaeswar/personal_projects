"""AI enablement guardrails for banking engineers (synthetic, offline).

Models the enablement layer a bank puts around AI coding assistants:
versioned approved prompt templates, deterministic scans of assistant
suggestions (secrets, PII, unsafe patterns), a verdict with a human
approval gate for code touching balances or payments, adoption metrics
per team, and a hash-chained audit log. No live LLM is called and no
real bank data is used; suggestions are plain text supplied by callers.
Language-agnostic by design: it reviews suggestion text, it does not
claim expertise in any particular application stack.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

SECRET_PATTERNS = [
    (r"(?i)(api[_-]?key|password|secret|token)\s*=\s*['\"][^'\"]+['\"]", "hardcoded secret"),
    (r"AKIA[0-9A-Z]{16}", "cloud access key"),
    (r"-----BEGIN (RSA |EC )?PRIVATE KEY-----", "private key material"),
]
PII_PATTERNS = [
    (r"\b\d{3}-\d{2}-\d{4}\b", "SSN-like number"),
    (r"\b(?:\d[ -]?){13,16}\b", "card/account-like number"),
]
UNSAFE_PATTERNS = [
    (r"\beval\s*\(", "eval() call"),
    (r"\bexec\s*\(", "exec() call"),
    (r"(?i)(select|insert|update|delete)\b[^'\"]*['\"]+\s*\+", "string-built SQL"),
    (r"(?i)verify\s*=\s*False", "TLS verification disabled"),
]
SENSITIVE_DOMAINS = ("balance", "payment", "transfer", "ledger", "account")


@dataclass(frozen=True)
class PromptTemplate:
    name: str
    version: int
    body: str
    approved: bool = False


class TemplateRegistry:
    """Versioned prompt templates; only approved versions may be used."""

    def __init__(self) -> None:
        self._templates: dict[str, list[PromptTemplate]] = {}

    def register(self, template: PromptTemplate) -> None:
        versions = self._templates.setdefault(template.name, [])
        if any(t.version == template.version for t in versions):
            raise ValueError(f"duplicate version {template.version} for {template.name}")
        versions.append(template)

    def approved(self, name: str) -> PromptTemplate:
        candidates = [t for t in self._templates.get(name, []) if t.approved]
        if not candidates:
            raise KeyError(f"no approved template named {name}")
        return max(candidates, key=lambda t: t.version)

    def render(self, name: str, **values: str) -> str:
        return self.approved(name).body.format(**values)


def default_registry() -> TemplateRegistry:
    registry = TemplateRegistry()
    registry.register(PromptTemplate(
        "api-endpoint", 1,
        "Draft a {language} REST endpoint for {resource} with input "
        "validation, unit tests, and no secrets or customer data.",
        approved=True))
    registry.register(PromptTemplate(
        "api-endpoint", 2,
        "Draft a {language} REST endpoint for {resource} with input "
        "validation, authorization checks, unit tests, and structured "
        "logging that excludes customer data.",
        approved=True))
    registry.register(PromptTemplate(
        "test-generation", 1,
        "Write parameterized tests for {function} covering edge cases, "
        "error paths, and regression cases; use synthetic data only.",
        approved=True))
    registry.register(PromptTemplate(
        "code-review", 1,
        "Review this change for correctness, security, and test gaps. "
        "Cite file and line for every finding; invent nothing.",
        approved=False))
    return registry


@dataclass
class Verdict:
    decision: str  # APPROVE, NEEDS_REVIEW, or BLOCK
    findings: list[str] = field(default_factory=list)
    requires_human_approval: bool = False


def scan_suggestion(text: str) -> list[str]:
    findings = []
    for patterns in (SECRET_PATTERNS, PII_PATTERNS, UNSAFE_PATTERNS):
        for pattern, label in patterns:
            if re.search(pattern, text):
                findings.append(label)
    return findings


def evaluate_suggestion(text: str, *, has_tests: bool,
                        domain: str = "") -> Verdict:
    """Verdict for one AI-assistant suggestion before a human merges it."""
    findings = scan_suggestion(text)
    blocking = [f for f in findings if f not in ("eval() call",)]
    sensitive = any(word in domain.lower() for word in SENSITIVE_DOMAINS)
    if blocking:
        return Verdict("BLOCK", findings, requires_human_approval=True)
    if findings or not has_tests or sensitive:
        reasons = list(findings)
        if not has_tests:
            reasons.append("no tests supplied with suggestion")
        if sensitive:
            reasons.append(f"sensitive banking domain: {domain}")
        return Verdict("NEEDS_REVIEW", reasons,
                       requires_human_approval=sensitive)
    return Verdict("APPROVE", [], requires_human_approval=False)


def adoption_metrics(events: list[dict]) -> dict:
    """Per-team acceptance/block rates from enablement events.

    Each event: {"team": str, "decision": str, "accepted": bool}.
    """
    by_team: dict[str, dict] = {}
    for event in events:
        stats = by_team.setdefault(
            event["team"], {"total": 0, "accepted": 0, "blocked": 0})
        stats["total"] += 1
        if event.get("accepted"):
            stats["accepted"] += 1
        if event.get("decision") == "BLOCK":
            stats["blocked"] += 1
    for stats in by_team.values():
        total = stats["total"]
        stats["acceptance_rate"] = round(stats["accepted"] / total, 3) if total else 0.0
        stats["block_rate"] = round(stats["blocked"] / total, 3) if total else 0.0
    return by_team


class AuditLog:
    """Append-only hash-chained log of enablement decisions."""

    def __init__(self) -> None:
        self.entries: list[dict] = []

    def append(self, actor: str, action: str, detail: str) -> dict:
        previous = self.entries[-1]["hash"] if self.entries else "GENESIS"
        payload = f"{previous}|{actor}|{action}|{detail}"
        entry = {"actor": actor, "action": action, "detail": detail,
                 "previous": previous,
                 "hash": hashlib.sha256(payload.encode()).hexdigest()}
        self.entries.append(entry)
        return entry

    def verify(self) -> bool:
        previous = "GENESIS"
        for entry in self.entries:
            payload = f"{previous}|{entry['actor']}|{entry['action']}|{entry['detail']}"
            if entry["previous"] != previous:
                return False
            if entry["hash"] != hashlib.sha256(payload.encode()).hexdigest():
                return False
            previous = entry["hash"]
        return True


def demo() -> dict:
    registry = default_registry()
    prompt = registry.render("api-endpoint", language="Java/Spring",
                             resource="loan summary")
    clean = evaluate_suggestion(
        "def total(rows): return sum(r.amount for r in rows)",
        has_tests=True, domain="reporting")
    risky = evaluate_suggestion(
        "password = 'hunter2'\nquery = \"SELECT * FROM loans WHERE id='\" + loan_id",
        has_tests=False, domain="payment posting")
    metrics = adoption_metrics([
        {"team": "lending", "decision": "APPROVE", "accepted": True},
        {"team": "lending", "decision": "BLOCK", "accepted": False},
        {"team": "cards", "decision": "NEEDS_REVIEW", "accepted": True},
    ])
    log = AuditLog()
    log.append("enablement", "evaluate", clean.decision)
    log.append("enablement", "evaluate", risky.decision)
    return {"prompt": prompt, "clean": clean.decision,
            "risky": risky.decision, "risky_findings": risky.findings,
            "metrics": metrics, "audit_ok": log.verify()}


if __name__ == "__main__":
    for key, value in demo().items():
        print(f"{key}: {value}")
