"""Prompt orchestration, RAG retrieval and model-API integration.

The applied-AI layer of the MLOps platform: versioned prompt templates,
keyword retrieval over a document store with a token-budget context packer,
a model-API client with retries and a fallback backend, and an end-to-end
RAG answer run that is traced, costed, screened and gated on groundedness.

No real model API is called: the default backend is a deterministic stub
whose answers quote only numbers found in the retrieved context, so every
run is reproducible offline. A real model backend plugs into the same
``generate(prompt)`` interface.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from .agentops import (AgentTracer, CostTracker, check_grounded, screen_pii,
                       screen_prompt_injection)

_WORD_RE = re.compile(r"[a-z0-9]+")
_VAR_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")


def estimate_tokens(text: str) -> int:
    """Rough token estimate: one token per word, minimum one per text."""
    return max(1, len(text.split()))


@dataclass
class PromptTemplate:
    """A versioned prompt template with named ``{placeholders}``."""

    name: str
    version: str
    template: str

    def render(self, **values: str) -> str:
        missing = [v for v in _VAR_RE.findall(self.template)
                   if v not in values]
        if missing:
            raise ValueError(
                f"template {self.name} v{self.version} missing variables: "
                + ", ".join(sorted(missing)))
        return _VAR_RE.sub(lambda m: str(values[m.group(1)]), self.template)


class PromptRegistry:
    """Versioned store of prompt templates; latest version wins."""

    def __init__(self):
        self._templates: dict[str, list[PromptTemplate]] = {}

    def register(self, template: PromptTemplate) -> None:
        versions = self._templates.setdefault(template.name, [])
        if any(t.version == template.version for t in versions):
            raise ValueError(
                f"{template.name} v{template.version} already registered")
        versions.append(template)

    def get(self, name: str, version: str | None = None) -> PromptTemplate:
        versions = self._templates.get(name)
        if not versions:
            raise KeyError(f"no prompt template named {name!r}")
        if version is None:
            return versions[-1]
        for template in versions:
            if template.version == version:
                return template
        raise KeyError(f"{name!r} has no version {version!r}")


@dataclass
class Document:
    doc_id: str
    text: str
    source: str = ""


@dataclass
class RetrievedDoc:
    doc: Document
    score: float


class Retriever:
    """Keyword retrieval: rank documents by token overlap with the query."""

    def __init__(self, documents: list[Document]):
        if not documents:
            raise ValueError("retriever needs at least one document")
        self.documents = documents

    def retrieve(self, query: str, top_k: int = 3) -> list[RetrievedDoc]:
        query_tokens = set(_WORD_RE.findall(query.lower()))
        if not query_tokens:
            raise ValueError("query has no searchable tokens")
        ranked = []
        for doc in self.documents:
            doc_tokens = set(_WORD_RE.findall(doc.text.lower()))
            overlap = query_tokens & doc_tokens
            score = len(overlap) / len(query_tokens)
            ranked.append(RetrievedDoc(doc, round(score, 4)))
        ranked.sort(key=lambda r: (-r.score, r.doc.doc_id))
        return [r for r in ranked if r.score > 0][:top_k]


def pack_context(docs: list[RetrievedDoc], max_tokens: int) -> str:
    """Pack retrieved docs into a token budget, highest score first.

    Docs that do not fit are dropped, never truncated mid-sentence, and the
    result names what was dropped so the gap is visible, not silent.
    """
    if max_tokens < 1:
        raise ValueError("max_tokens must be at least 1")
    kept, dropped, used = [], [], 0
    for item in docs:
        text = f"[{item.doc.doc_id}] {item.doc.text}"
        cost = estimate_tokens(text)
        if kept and used + cost > max_tokens:
            dropped.append(item.doc.doc_id)
            continue
        kept.append(text)
        used += cost
    packed = "\n".join(kept)
    if dropped:
        packed += f"\n[omitted for token budget: {', '.join(dropped)}]"
    return packed


class TransientModelError(Exception):
    """A retryable failure from the model API (timeout, 5xx, rate limit)."""


class StubModelBackend:
    """Deterministic stand-in model: answers using only the prompt's context.

    It extracts the numbers present in the packed context and answers with
    them, so a grounded answer is the expected outcome and any number it
    invents is caught by the groundedness check. ``fail_times`` simulates
    transient API failures for retry tests.
    """

    def __init__(self, fail_times: int = 0):
        self.fail_times = fail_times
        self.calls = 0

    def generate(self, prompt: str) -> str:
        self.calls += 1
        if self.calls <= self.fail_times:
            raise TransientModelError(
                f"simulated transient failure (call {self.calls})")
        numbers = re.findall(r"\d+(?:\.\d+)?", prompt)
        if numbers:
            return ("Based on the retrieved context, the value is "
                    f"{numbers[0]}.")
        return "The retrieved context contains no numeric value to report."


class ModelApiClient:
    """Model-API client: retries transient failures, then falls back.

    ``primary`` is tried first; after ``max_retries`` transient failures the
    ``fallback`` backend answers instead. A non-transient exception is
    raised immediately — it is a bug, not a blip.
    """

    def __init__(self, primary, fallback=None, max_retries: int = 2,
                 backoff_seconds: float = 0.0):
        self.primary = primary
        self.fallback = fallback
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds

    def generate(self, prompt: str) -> dict:
        attempts = 0
        last_error = None
        while attempts <= self.max_retries:
            try:
                answer = self.primary.generate(prompt)
                return {"answer": answer, "backend": "primary",
                        "attempts": attempts + 1, "fallback_used": False}
            except TransientModelError as exc:
                last_error = exc
                attempts += 1
                if self.backoff_seconds:
                    time.sleep(self.backoff_seconds)
        if self.fallback is None:
            raise TransientModelError(
                f"primary failed after {attempts} attempts: {last_error}")
        return {"answer": self.fallback.generate(prompt),
                "backend": "fallback", "attempts": attempts,
                "fallback_used": True}


@dataclass
class RagRunReport:
    question: str
    answer: str
    grounded: bool
    unsupported_numbers: list[str] = field(default_factory=list)
    retrieved_ids: list[str] = field(default_factory=list)
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    fallback_used: bool = False
    guardrail_blocked: bool = False

    def summary(self) -> dict:
        return {"grounded": self.grounded,
                "unsupported_numbers": self.unsupported_numbers,
                "retrieved": self.retrieved_ids,
                "latency_ms": round(self.latency_ms, 2),
                "cost_usd": round(self.cost_usd, 6),
                "fallback_used": self.fallback_used,
                "guardrail_blocked": self.guardrail_blocked}


def run_rag_answer(question: str, retriever: Retriever,
                   registry: PromptRegistry, template_name: str,
                   client: ModelApiClient, tracer: AgentTracer,
                   costs: CostTracker, max_context_tokens: int = 200,
                   top_k: int = 3) -> RagRunReport:
    """Orchestrate one RAG answer: retrieve, pack, render, screen, call.

    Guardrail screens run before the model call: a PII hit or a prompt
    injection marker blocks the call and the report says so. The answer is
    then checked for groundedness against the packed context.
    """
    started = time.time()
    span = tracer.start("rag-answer")
    retrieved = retriever.retrieve(question, top_k=top_k)
    context = pack_context(retrieved, max_context_tokens)
    prompt = registry.get(template_name).render(
        question=question, context=context)
    if screen_pii(prompt)["blocked"] or \
            screen_prompt_injection(prompt)["blocked"]:
        tracer.finish(span, status="blocked", detail="guardrail screen")
        return RagRunReport(question=question, answer="",
                            grounded=False,
                            retrieved_ids=[r.doc.doc_id for r in retrieved],
                            latency_ms=(time.time() - started) * 1000,
                            guardrail_blocked=True)
    result = client.generate(prompt)
    answer = result["answer"]
    costs.log_call(f"rag-{len(costs.calls) + 1}",
                   prompt_tokens=estimate_tokens(prompt),
                   completion_tokens=estimate_tokens(answer))
    grounded = check_grounded(answer, context)
    tracer.finish(span, detail="rag answer complete")
    return RagRunReport(
        question=question, answer=answer,
        grounded=grounded["grounded"],
        unsupported_numbers=grounded["unsupported"],
        retrieved_ids=[r.doc.doc_id for r in retrieved],
        latency_ms=(time.time() - started) * 1000,
        cost_usd=costs.total_cost,
        fallback_used=result["fallback_used"])


def evaluate_rag_run(report: RagRunReport, max_latency_ms: float = 5000.0,
                     max_cost_usd: float = 1.0) -> dict:
    """Gate a RAG run: grounded, inside latency and cost budgets, unblocked."""
    failures = []
    if report.guardrail_blocked:
        failures.append("blocked by guardrail screen")
    if not report.grounded:
        failures.append(
            "answer cites numbers not in retrieved context: "
            + ", ".join(report.unsupported_numbers))
    if report.latency_ms > max_latency_ms:
        failures.append(
            f"latency {report.latency_ms:.1f}ms exceeds {max_latency_ms}ms")
    if report.cost_usd > max_cost_usd:
        failures.append(
            f"cost ${report.cost_usd:.4f} exceeds ${max_cost_usd:.4f}")
    return {"pass": not failures, "failures": failures}
