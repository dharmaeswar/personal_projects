"""AI-assisted troubleshooting workflows for the support platform.

The Customer Centric Engineering side of support work is not just
answering tickets: it is building the tooling that makes the next
investigation faster — a shared prompt library, log diagnosis that
suggests a fix from a known-error knowledge base, and an escalation
score that says which tickets need a human now.

Nothing here calls a real LLM. The "AI" is a deterministic, rule-based
stand-in so every run is reproducible offline: prompt templates render
from variables, log diagnosis matches keyword signatures, and the
escalation score is arithmetic over priority, SLA state and repeat
count. A real deployment swaps the diagnosis step for an LLM call
behind the same interface; the library, scoring and audit trail do not
change. All tickets, logs and knowledge-base entries are synthetic.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .tickets import Priority, Ticket


@dataclass(frozen=True)
class PromptTemplate:
    """One shared troubleshooting prompt, versioned per product area."""

    name: str
    product_area: str
    text: str
    version: int = 1

    def render(self, variables: dict) -> str:
        """Fill ``{placeholders}``; unknown placeholders raise KeyError."""
        missing = {
            name
            for name in re.findall(r"\{([a-z_]+)\}", self.text)
            if name not in variables
        }
        if missing:
            raise KeyError(
                f"template {self.name!r} missing variables: {sorted(missing)}"
            )
        return self.text.format(**variables)


class PromptLibrary:
    """Versioned prompt templates, looked up by product area."""

    def __init__(self) -> None:
        self._templates: dict[str, PromptTemplate] = {}

    def add(self, template: PromptTemplate) -> None:
        key = f"{template.product_area}:{template.name}"
        if key in self._templates:
            raise ValueError(f"template already exists: {key}")
        self._templates[key] = template

    def get(self, product_area: str, name: str) -> PromptTemplate:
        try:
            return self._templates[f"{product_area}:{name}"]
        except KeyError:
            raise KeyError(
                f"no template {name!r} for product area {product_area!r}"
            ) from None

    def list_for_area(self, product_area: str) -> list[PromptTemplate]:
        return sorted(
            (t for t in self._templates.values()
             if t.product_area == product_area),
            key=lambda t: t.name,
        )


@dataclass(frozen=True)
class ErrorSignature:
    """One known error: keywords to match, the fix, and its KB article."""

    id: str
    keywords: tuple
    fix: str
    kb_article: str
    severity: str = "medium"


@dataclass
class Finding:
    """A matched signature, with how strongly the log supports it."""

    signature_id: str
    matched_keywords: tuple
    fix: str
    kb_article: str
    severity: str

    @property
    def confidence(self) -> float:
        """Fraction of the signature's keywords found in the log."""
        return len(self.matched_keywords) / max(1, self._total_keywords)

    _total_keywords: int = 0


def diagnose(log_text: str, signatures) -> list[Finding]:
    """Match a log against known-error signatures, best match first.

    A signature matches when at least one of its keywords appears in
    the log (case-insensitive, whole-word). Findings are ranked by
    matched-keyword count, then by severity (critical first). A log with
    no matches returns an empty list — never a guessed fix.
    """
    severity_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    findings = []
    for sig in signatures:
        matched = tuple(
            kw for kw in sig.keywords
            if re.search(rf"\b{re.escape(kw)}\b", log_text, re.IGNORECASE)
        )
        if not matched:
            continue
        finding = Finding(
            signature_id=sig.id,
            matched_keywords=matched,
            fix=sig.fix,
            kb_article=sig.kb_article,
            severity=sig.severity,
            _total_keywords=len(sig.keywords),
        )
        findings.append(finding)
    findings.sort(
        key=lambda f: (-len(f.matched_keywords), severity_rank[f.severity])
    )
    return findings


PRIORITY_WEIGHT = {
    Priority.URGENT: 40,
    Priority.HIGH: 25,
    Priority.NORMAL: 10,
    Priority.LOW: 0,
}

ESCALATE_AT = 50


def escalation_score(ticket: Ticket, sla_breached: bool,
                     repeat_count: int) -> int:
    """Score how urgently a ticket needs a human.

    Priority is the base; an SLA breach adds 30; each repeat report of
    the same issue adds 5 (capped at 15). At 50 or above the ticket
    escalates. The arithmetic is transparent so an engineer can audit
    why a ticket escalated — no black-box score.
    """
    if repeat_count < 0:
        raise ValueError("repeat_count cannot be negative")
    score = PRIORITY_WEIGHT[ticket.priority]
    if sla_breached:
        score += 30
    score += min(repeat_count, 3) * 5
    return score


def should_escalate(ticket: Ticket, sla_breached: bool,
                    repeat_count: int) -> bool:
    """True when the ticket's escalation score clears the threshold."""
    return escalation_score(ticket, sla_breached, repeat_count) >= ESCALATE_AT


def build_workflow_run(ticket: Ticket, library: PromptLibrary,
                       template_name: str, log_text: str,
                       signatures) -> dict:
    """Run one AI-assisted troubleshooting pass over a ticket.

    Renders the product area's prompt template with the ticket's
    subject and id, diagnoses the attached log, and scores escalation.
    Returns a dict the agent records on the ticket — the prompt used,
    the findings, and the escalation decision — so the work is auditable.
    """
    template = library.get(ticket.product_area, template_name)
    prompt = template.render(
        {"subject": ticket.subject, "ticket_id": str(ticket.id)}
    )
    findings = diagnose(log_text, signatures)
    score = escalation_score(ticket, False, 0)
    return {
        "ticket_id": ticket.id,
        "template": f"{template.name} v{template.version}",
        "prompt": prompt,
        "findings": [
            {
                "signature": f.signature_id,
                "fix": f.fix,
                "kb_article": f.kb_article,
                "confidence": round(f.confidence, 2),
            }
            for f in findings
        ],
        "escalation_score": score,
        "escalate": score >= ESCALATE_AT,
    }
