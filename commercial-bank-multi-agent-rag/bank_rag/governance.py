"""Enterprise AI governance layer (added Dec 11, 2026 for SEI Data Scientist II).

Wraps the multi-agent RAG pipeline with the controls an enterprise AI team
needs before a copilot reaches business users:

- Prompt registry: versioned prompt templates; only an approved version can
  render, so a prompt change is a reviewed release, not a silent edit.
- Input guardrails: prompt-injection phrases and PII (email, SSN-shaped,
  card-shaped numbers) are detected before retrieval; PII is redacted.
- Output guardrails: answers must carry citations and contain no PII.
- Observability: every governed run emits a trace record (steps, latency,
  guardrail verdicts) that aggregates into success / block rates.
- Evaluation gate: a seeded case set must pass accuracy and groundedness
  thresholds before a prompt version may be approved for release.

Deterministic and offline, like the rest of the project: no live LLM calls.
A production deployment swaps the pattern checks for a model-based classifier
and the in-memory trace store for the platform's telemetry sink.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

_INJECTION_PATTERNS = [
    r"ignore (all )?(previous|prior|above) instructions",
    r"disregard (the )?(system|developer) prompt",
    r"you are now (a|an) ",
    r"reveal (your )?(system prompt|instructions)",
    r"act as if you have no (rules|restrictions)",
]
_PII_PATTERNS = {
    "email": r"[\w.+-]+@[\w-]+\.[\w.]+",
    "ssn": r"\b\d{3}-\d{2}-\d{4}\b",
    "card": r"\b(?:\d[ -]?){13,16}\b",
}


@dataclass
class PromptTemplate:
    name: str
    version: int
    body: str
    status: str = "draft"  # draft -> approved -> retired

    def render(self, **slots: str) -> str:
        if self.status != "approved":
            raise ValueError(f"prompt {self.name} v{self.version} is {self.status}, not approved")
        missing = [s for s in re.findall(r"\{(\w+)\}", self.body) if s not in slots]
        if missing:
            raise ValueError(f"missing prompt slots: {missing}")
        return self.body.format(**slots)


class PromptRegistry:
    """Versioned prompts; approving a version retires the previous approved one."""

    def __init__(self) -> None:
        self._templates: list[PromptTemplate] = []

    def register(self, name: str, body: str) -> PromptTemplate:
        version = 1 + max((t.version for t in self._templates if t.name == name), default=0)
        template = PromptTemplate(name=name, version=version, body=body)
        self._templates.append(template)
        return template

    def approve(self, name: str, version: int) -> PromptTemplate:
        target = self._find(name, version)
        for t in self._templates:
            if t.name == name and t.status == "approved":
                t.status = "retired"
        target.status = "approved"
        return target

    def approved(self, name: str) -> PromptTemplate:
        for t in self._templates:
            if t.name == name and t.status == "approved":
                return t
        raise KeyError(f"no approved prompt named {name!r}")

    def _find(self, name: str, version: int) -> PromptTemplate:
        for t in self._templates:
            if t.name == name and t.version == version:
                return t
        raise KeyError(f"no prompt {name!r} v{version}")


@dataclass
class GuardrailVerdict:
    allowed: bool
    findings: list[str] = field(default_factory=list)
    redacted_text: str = ""


def check_input(text: str) -> GuardrailVerdict:
    """Block injection attempts; redact PII instead of blocking the question."""
    findings: list[str] = []
    lowered = text.lower()
    for pattern in _INJECTION_PATTERNS:
        if re.search(pattern, lowered):
            findings.append(f"prompt-injection pattern: {pattern}")
    redacted = text
    for kind, pattern in _PII_PATTERNS.items():
        if re.search(pattern, redacted):
            findings.append(f"pii redacted: {kind}")
            redacted = re.sub(pattern, f"[REDACTED-{kind.upper()}]", redacted)
    blocked = any(f.startswith("prompt-injection") for f in findings)
    return GuardrailVerdict(allowed=not blocked, findings=findings, redacted_text=redacted)


def check_output(answer: str, citations: list[str]) -> GuardrailVerdict:
    """An enterprise answer ships only with citations and without PII."""
    findings: list[str] = []
    if not citations:
        findings.append("missing citations")
    for kind, pattern in _PII_PATTERNS.items():
        if re.search(pattern, answer):
            findings.append(f"pii in answer: {kind}")
    return GuardrailVerdict(allowed=not findings, findings=findings, redacted_text=answer)


@dataclass
class RunTrace:
    question: str
    steps: list[str]
    latency_ms: float
    input_allowed: bool
    output_allowed: bool
    findings: list[str] = field(default_factory=list)


class TraceStore:
    """In-memory observability sink: aggregates success and block rates."""

    def __init__(self) -> None:
        self.traces: list[RunTrace] = []

    def record(self, trace: RunTrace) -> None:
        self.traces.append(trace)

    def summary(self) -> dict:
        total = len(self.traces)
        if total == 0:
            return {"runs": 0, "success_rate": 0.0, "blocked_rate": 0.0, "avg_latency_ms": 0.0}
        ok = sum(1 for t in self.traces if t.input_allowed and t.output_allowed)
        blocked = sum(1 for t in self.traces if not t.input_allowed)
        return {
            "runs": total,
            "success_rate": round(ok / total, 3),
            "blocked_rate": round(blocked / total, 3),
            "avg_latency_ms": round(sum(t.latency_ms for t in self.traces) / total, 3),
        }


def governed_run(question: str, answer_fn, traces: TraceStore) -> dict:
    """Run answer_fn(redacted_question) -> (answer, citations) under guardrails."""
    start = time.perf_counter()
    steps = ["input-guardrail"]
    verdict_in = check_input(question)
    if not verdict_in.allowed:
        trace = RunTrace(question, steps, (time.perf_counter() - start) * 1000,
                         False, False, verdict_in.findings)
        traces.record(trace)
        return {"status": "blocked", "answer": "", "citations": [], "findings": verdict_in.findings}
    steps.append("retrieve-and-answer")
    answer, citations = answer_fn(verdict_in.redacted_text)
    steps.append("output-guardrail")
    verdict_out = check_output(answer, citations)
    findings = verdict_in.findings + verdict_out.findings
    trace = RunTrace(question, steps, (time.perf_counter() - start) * 1000,
                     True, verdict_out.allowed, findings)
    traces.record(trace)
    status = "ok" if verdict_out.allowed else "held"
    return {"status": status, "answer": answer if verdict_out.allowed else "",
            "citations": citations, "findings": findings}


def evaluation_gate(cases: list[dict], min_accuracy: float = 0.9,
                    min_grounded: float = 1.0) -> dict:
    """Release gate: seeded cases carry expected substrings and grounded flags."""
    if not cases:
        raise ValueError("evaluation gate needs at least one case")
    correct = sum(1 for c in cases if c["expected"].lower() in c["answer"].lower())
    grounded = sum(1 for c in cases if c["grounded"])
    accuracy = correct / len(cases)
    grounded_rate = grounded / len(cases)
    return {
        "cases": len(cases),
        "accuracy": round(accuracy, 3),
        "grounded_rate": round(grounded_rate, 3),
        "passed": accuracy >= min_accuracy and grounded_rate >= min_grounded,
    }
