"""AgentOps: LLM / agentic-AI evaluation, tracing and guardrails.

The GenAI layer of the MLOps platform: groundedness evaluation for RAG
answers (every number an answer claims must appear in its cited context),
a PII guardrail, a prompt-injection screen, per-call cost tracking against
a budget, and a trace of spans so a bad agent run can be replayed.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_INJECTION_MARKERS = (
    "ignore previous instructions", "ignore all previous",
    "you are now", "system prompt", "disregard your instructions",
)


@dataclass
class TraceSpan:
    name: str
    started_at: float
    ended_at: float = 0.0
    status: str = "ok"
    detail: str = ""

    @property
    def duration_ms(self) -> float:
        return (self.ended_at - self.started_at) * 1000


class AgentTracer:
    def __init__(self):
        self.spans: list[TraceSpan] = []

    def start(self, name: str) -> TraceSpan:
        span = TraceSpan(name, time.time())
        self.spans.append(span)
        return span

    def finish(self, span: TraceSpan, status: str = "ok", detail: str = "") -> None:
        span.ended_at = time.time()
        span.status = status
        span.detail = detail

    def summary(self) -> dict:
        return {
            "spans": len(self.spans),
            "failed": sum(1 for s in self.spans if s.status != "ok"),
            "total_ms": round(sum(s.duration_ms for s in self.spans), 2),
        }


def check_grounded(answer: str, context: str) -> dict:
    """Every number in the answer must appear in the cited context."""
    claimed = _NUMBER_RE.findall(answer)
    unsupported = [n for n in claimed if n not in context]
    return {"grounded": not unsupported, "claimed_numbers": claimed,
            "unsupported": unsupported}


def screen_pii(text: str) -> dict:
    hits = []
    if _EMAIL_RE.search(text):
        hits.append("email")
    if _SSN_RE.search(text):
        hits.append("ssn-like")
    return {"blocked": bool(hits), "hits": hits}


def screen_prompt_injection(text: str) -> dict:
    lowered = text.lower()
    hits = [m for m in _INJECTION_MARKERS if m in lowered]
    return {"blocked": bool(hits), "hits": hits}


class CostTracker:
    """Per-call token cost tracking against a run budget."""

    def __init__(self, price_per_1k_tokens: float, budget_usd: float):
        self.price_per_1k = price_per_1k_tokens
        self.budget = budget_usd
        self.total_tokens = 0
        self.total_cost = 0.0
        self.calls: list[dict] = []

    def log_call(self, call_id: str, prompt_tokens: int,
                 completion_tokens: int) -> dict:
        tokens = prompt_tokens + completion_tokens
        cost = tokens / 1000 * self.price_per_1k
        self.total_tokens += tokens
        self.total_cost += cost
        record = {"call_id": call_id, "tokens": tokens,
                  "cost_usd": round(cost, 6),
                  "over_budget": self.total_cost > self.budget}
        self.calls.append(record)
        return record

    def summary(self) -> dict:
        return {"calls": len(self.calls), "total_tokens": self.total_tokens,
                "total_cost_usd": round(self.total_cost, 6),
                "budget_usd": self.budget,
                "over_budget": self.total_cost > self.budget}
