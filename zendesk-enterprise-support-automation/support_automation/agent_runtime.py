"""AI-native ITSM agent runtime: orchestration, grounding, evaluation.

Added Dec 14, 2026 for the Serval Software Engineer role (AI platform
for IT / AI-native ITSM). It layers an agent runtime over the ticket
platform in this package:

- **Orchestration** — a fixed plan (classify -> retrieve -> propose ->
  gate -> execute -> evaluate) where every step appends to an audit
  trail, so a run can be replayed end to end.
- **Retrieval / grounding** — answers are extractive over a seeded
  knowledge base, carry citations, and refuse when no passage supports
  the request (grounding gate).
- **Tool execution with approval gates** — read-only tools run freely;
  state-changing tools (password reset, access grant, device wipe)
  need an explicit human approval, and a missing approval is a denial.
- **Evaluation** — a labeled case set scores resolution correctness,
  grounding, and escalation decisions before any change ships.

Nothing here calls a real LLM: classification and retrieval are
deterministic stand-ins so runs are reproducible offline. A live model
plugs into the same step interfaces. All data is synthetic.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

STOPWORDS = {
    "the", "a", "an", "to", "of", "for", "my", "i", "is", "in", "on",
    "and", "or", "me", "please", "can", "how", "do", "with",
}


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOPWORDS}


@dataclass(frozen=True)
class KBArticle:
    article_id: str
    title: str
    body: str
    category: str


@dataclass(frozen=True)
class Citation:
    article_id: str
    title: str
    score: float


class KnowledgeBase:
    """Seeded KB with token-overlap retrieval and a grounding threshold."""

    def __init__(self, articles: list[KBArticle], min_score: float = 0.34):
        if not articles:
            raise ValueError("knowledge base needs at least one article")
        self._articles = articles
        self.min_score = min_score

    def retrieve(self, query: str, top_k: int = 3) -> list[tuple[KBArticle, float]]:
        q = _tokens(query)
        if not q:
            return []
        scored = []
        for art in self._articles:
            overlap = len(q & _tokens(art.title + " " + art.body))
            score = overlap / len(q)
            if score >= self.min_score:
                scored.append((art, round(score, 3)))
        scored.sort(key=lambda pair: (-pair[1], pair[0].article_id))
        return scored[:top_k]


# Intent -> (tool name, state-changing?). Read-only tools auto-run;
# state-changing tools are approval-gated.
INTENT_TOOLS: dict[str, tuple[str, bool]] = {
    "password_reset": ("reset_password", True),
    "access_request": ("grant_access", True),
    "device_issue": ("run_device_diagnostics", False),
    "software_install": ("install_software", True),
    "how_to": ("answer_from_kb", False),
}

INTENT_KEYWORDS: dict[str, set[str]] = {
    "password_reset": {"password", "locked", "login", "sign", "reset", "mfa"},
    "access_request": {"access", "permission", "grant", "vpn", "group"},
    "device_issue": {"laptop", "slow", "battery", "screen", "wifi", "crash"},
    "software_install": {"install", "software", "license", "app", "update"},
}


def classify(text: str) -> str:
    tokens = _tokens(text)
    best, best_hits = "how_to", 0
    for intent, keywords in INTENT_KEYWORDS.items():
        hits = len(tokens & keywords)
        if hits > best_hits:
            best, best_hits = intent, hits
    return best


@dataclass
class AgentRun:
    request: str
    intent: str = ""
    citations: list[Citation] = field(default_factory=list)
    grounded: bool = False
    proposed_tool: str = ""
    needs_approval: bool = False
    approved: bool | None = None
    executed: bool = False
    escalated: bool = False
    answer: str = ""
    trail: list[str] = field(default_factory=list)


class ITSMAgent:
    """Deterministic agent: classify, ground, gate, execute, audit."""

    def __init__(self, kb: KnowledgeBase):
        self.kb = kb
        self.executed_actions: list[tuple[str, str]] = []

    def run(self, request: str, approver=None) -> AgentRun:
        run = AgentRun(request=request)
        run.intent = classify(request)
        run.trail.append(f"classify:{run.intent}")

        hits = self.kb.retrieve(request)
        run.citations = [Citation(a.article_id, a.title, s) for a, s in hits]
        run.grounded = bool(hits)
        run.trail.append(f"retrieve:{len(hits)}")

        if not run.grounded:
            # Grounding gate: never act or answer without KB support.
            run.escalated = True
            run.answer = "No supporting knowledge-base article; escalated to IT."
            run.trail.append("escalate:ungrounded")
            return run

        tool, state_changing = INTENT_TOOLS[run.intent]
        run.proposed_tool = tool
        run.needs_approval = state_changing
        run.trail.append(f"propose:{tool}")

        if state_changing:
            run.approved = bool(approver(request, tool)) if approver else False
            run.trail.append(f"approval:{run.approved}")
            if not run.approved:
                run.escalated = True
                run.answer = f"{tool} needs human approval; escalated to IT."
                run.trail.append("escalate:unapproved")
                return run

        self.executed_actions.append((tool, request))
        run.executed = True
        top = hits[0][0]
        run.answer = f"{top.body} [source: {top.article_id}]"
        run.trail.append(f"execute:{tool}")
        return run


@dataclass(frozen=True)
class EvalCase:
    request: str
    expected_intent: str
    expect_grounded: bool
    expect_escalated: bool
    approve: bool = False


@dataclass(frozen=True)
class EvalReport:
    total: int
    intent_accuracy: float
    grounding_accuracy: float
    escalation_accuracy: float
    failures: tuple[str, ...]


def evaluate(agent: ITSMAgent, cases: list[EvalCase]) -> EvalReport:
    """Score the agent on labeled cases; failures name the request."""
    if not cases:
        raise ValueError("evaluation needs at least one case")
    intent_ok = ground_ok = esc_ok = 0
    failures: list[str] = []
    for case in cases:
        approver = (lambda req, tool: True) if case.approve else None
        run = agent.run(case.request, approver=approver)
        checks = [
            run.intent == case.expected_intent,
            run.grounded == case.expect_grounded,
            run.escalated == case.expect_escalated,
        ]
        intent_ok += checks[0]
        ground_ok += checks[1]
        esc_ok += checks[2]
        if not all(checks):
            failures.append(case.request)
    n = len(cases)
    return EvalReport(
        total=n,
        intent_accuracy=round(intent_ok / n, 3),
        grounding_accuracy=round(ground_ok / n, 3),
        escalation_accuracy=round(esc_ok / n, 3),
        failures=tuple(failures),
    )


def seed_kb() -> KnowledgeBase:
    return KnowledgeBase([
        KBArticle("KB-001", "Reset a locked account password",
                  "Use the self-service portal to reset your password and "
                  "re-enroll MFA after a lockout.", "identity"),
        KBArticle("KB-002", "Request VPN and group access",
                  "Access requests need manager approval; VPN group access "
                  "is granted for 90 days at a time.", "access"),
        KBArticle("KB-003", "Laptop running slow or crashing",
                  "Run device diagnostics, check battery health and wifi "
                  "signal, then restart before escalating.", "device"),
        KBArticle("KB-004", "Install approved software",
                  "Install software from the company catalog; licensed "
                  "apps check out a license automatically.", "software"),
    ])
