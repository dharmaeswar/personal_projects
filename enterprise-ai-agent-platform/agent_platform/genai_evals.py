"""Programmatic GenAI evaluation and governance for agentic/RAG systems.

Synthetic and offline: scores are computed from supplied eval records,
never from a live LLM, Vertex AI, Bedrock, or vector database. A real
model plugs into the same record shape (answer, cited passages, latency,
cost, task outcome) so evals run identically before and after deployment.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

PII_PATTERNS = {
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
    "ssn_like": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "card_like": re.compile(r"\b(?:\d[ -]?){13,16}\b"),
}


@dataclass
class EvalRecord:
    case_id: str
    answer_claims: list[str]          # atomic claims in the model answer
    supported_claims: list[str]       # claims backed by retrieved passages
    latency_ms: float
    cost_usd: float
    task_success: bool
    answer_text: str = ""


@dataclass
class EvalReport:
    n: int
    groundedness: float               # supported / total claims
    hallucination_rate: float         # 1 - groundedness
    task_success_rate: float
    p95_latency_ms: float
    mean_cost_usd: float
    guardrail_violations: list[str] = field(default_factory=list)

    def passes(self, *, min_groundedness=0.9, max_p95_ms=2000.0,
               max_mean_cost=0.05, min_task_success=0.8) -> bool:
        return (self.groundedness >= min_groundedness
                and self.p95_latency_ms <= max_p95_ms
                and self.mean_cost_usd <= max_mean_cost
                and self.task_success_rate >= min_task_success
                and not self.guardrail_violations)


def groundedness(rec: EvalRecord) -> float:
    if not rec.answer_claims:
        return 1.0  # refusal / no claims: nothing unsupported
    supported = len(set(rec.supported_claims) & set(rec.answer_claims))
    return supported / len(set(rec.answer_claims))


def guardrail_check(text: str, blocked_terms: tuple[str, ...] = ()) -> list[str]:
    hits = [name for name, pat in PII_PATTERNS.items() if pat.search(text)]
    low = text.lower()
    hits += [f"blocked:{t}" for t in blocked_terms if t.lower() in low]
    return hits


def p95(values: list[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, math.ceil(0.95 * len(s)) - 1)]


def evaluate(records: list[EvalRecord],
             blocked_terms: tuple[str, ...] = ()) -> EvalReport:
    if not records:
        raise ValueError("no eval records")
    g = sum(groundedness(r) for r in records) / len(records)
    violations: list[str] = []
    for r in records:
        violations += [f"{r.case_id}:{h}"
                       for h in guardrail_check(r.answer_text, blocked_terms)]
    return EvalReport(
        n=len(records), groundedness=g, hallucination_rate=1 - g,
        task_success_rate=sum(r.task_success for r in records) / len(records),
        p95_latency_ms=p95([r.latency_ms for r in records]),
        mean_cost_usd=sum(r.cost_usd for r in records) / len(records),
        guardrail_violations=violations)


@dataclass
class ModelOption:
    name: str
    cost_per_call: float
    p95_latency_ms: float
    quality: float                    # eval groundedness, 0..1


def route_model(options: list[ModelOption], *, max_cost: float,
                max_p95_ms: float, min_quality: float) -> ModelOption | None:
    """Cheapest model meeting quality/latency budgets; None if none fit."""
    ok = [o for o in options if o.cost_per_call <= max_cost
          and o.p95_latency_ms <= max_p95_ms and o.quality >= min_quality]
    return min(ok, key=lambda o: o.cost_per_call) if ok else None


def cache_key(query: str) -> str:
    """Semantic-cache key: case/punctuation/whitespace-normalized query."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", query.lower())).strip()


class SemanticCache:
    def __init__(self, ttl_steps: int = 100):
        self.ttl = ttl_steps
        self._store: dict[str, tuple[int, str]] = {}
        self._step = 0
        self.hits = 0

    def get(self, query: str) -> str | None:
        self._step += 1
        item = self._store.get(cache_key(query))
        if item and self._step - item[0] <= self.ttl:
            self.hits += 1
            return item[1]
        return None

    def put(self, query: str, answer: str) -> None:
        self._step += 1
        self._store[cache_key(query)] = (self._step, answer)


if __name__ == "__main__":
    demo = [EvalRecord(f"c{i}", ["a", "b"], ["a", "b"] if i % 5 else ["a"],
                       400 + 10 * i, 0.01, i % 5 != 0, "grounded answer")
            for i in range(20)]
    rep = evaluate(demo)
    print(rep)
    print("gate passes:", rep.passes())
