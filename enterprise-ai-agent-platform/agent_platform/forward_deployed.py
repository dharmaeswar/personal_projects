"""Forward-deployed AI delivery kit (Verizon R-1104959 update, Dec 17, 2026).

Models the loop a forward deployed AI engineer runs with a business unit:
discover how work is done today and decide whether a problem needs AI,
simple automation, or a process change; build an agent workflow with
logging, approval steps, human review and fallback; connect it to business
data through a retrieval pipeline (search, filtering, re-ranking, caching);
then evaluate and monitor quality, speed, cost and failures in production.

Deterministic and offline: no live LLM, Domino, Airflow, Kubernetes or
Verizon system is called or claimed. A live model plugs into the same
workflow-step interface; retrieval scoring is a local stand-in.
"""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field


# --- 1. Discovery: AI vs simple automation vs process change ----------------

@dataclass
class DiscoveryCase:
    """One operational problem found in discovery sessions with a team."""
    name: str
    monthly_volume: int          # cases handled per month
    minutes_per_case: float      # analyst time today
    unstructured_share: float    # 0..1 of input that is free text / documents
    rules_stable: bool           # decision rules are fixed and codifiable
    judgment_needed: bool        # outcome needs human judgment, not just rules
    data_available: bool         # business data exists to ground answers

    def __post_init__(self):
        if not 0.0 <= self.unstructured_share <= 1.0:
            raise ValueError("unstructured_share must be in [0, 1]")
        if self.monthly_volume < 0 or self.minutes_per_case < 0:
            raise ValueError("volume and minutes must be non-negative")

    @property
    def monthly_hours(self) -> float:
        return self.monthly_volume * self.minutes_per_case / 60.0

    def recommend(self) -> dict:
        """Decide AI, simple automation, or process change, with reasons."""
        reasons = []
        if not self.data_available and self.unstructured_share > 0.5:
            verdict = "process_change"
            reasons.append("no grounding data for unstructured input; fix data capture first")
        elif self.rules_stable and not self.judgment_needed and self.unstructured_share < 0.3:
            verdict = "simple_automation"
            reasons.append("stable codifiable rules on structured input; no LLM needed")
        elif self.unstructured_share >= 0.3 or self.judgment_needed:
            verdict = "ai_solution"
            reasons.append("unstructured input or judgment work suits retrieval/agents")
            if not self.data_available:
                reasons.append("grounding data must be connected before launch")
        else:
            verdict = "simple_automation"
            reasons.append("structured, rule-like work; automate deterministically")
        return {"case": self.name, "verdict": verdict,
                "monthly_hours": round(self.monthly_hours, 2), "reasons": reasons}


def rank_opportunities(cases: list[DiscoveryCase]) -> list[dict]:
    """Rank discovery cases by monthly hours, largest opportunity first."""
    return sorted((c.recommend() for c in cases),
                  key=lambda r: r["monthly_hours"], reverse=True)


# --- 2. Retrieval pipeline: search, filtering, re-ranking, caching ----------

@dataclass
class Document:
    doc_id: str
    title: str
    text: str
    team: str = "all"
    access: str = "internal"     # internal | restricted


def _tokens(text: str) -> set[str]:
    return {t.strip(".,;:!?()[]").lower() for t in text.split() if len(t) > 2}


class RetrievalPipeline:
    """Search + access/team filtering + re-ranking + result caching."""

    def __init__(self, documents: list[Document], cache_ttl_s: float = 300.0):
        self.documents = documents
        self.cache_ttl_s = cache_ttl_s
        self._cache: dict[str, tuple[float, list[dict]]] = {}
        self.cache_hits = 0
        self.cache_misses = 0

    def search(self, query: str, team: str = "all",
               allow_restricted: bool = False, top_k: int = 3,
               now: float | None = None) -> list[dict]:
        now = time.time() if now is None else now
        key = hashlib.sha256(
            f"{query}|{team}|{allow_restricted}|{top_k}".encode()).hexdigest()
        cached = self._cache.get(key)
        if cached and now - cached[0] <= self.cache_ttl_s:
            self.cache_hits += 1
            return [dict(r) for r in cached[1]]
        self.cache_misses += 1
        q = _tokens(query)
        scored = []
        for doc in self.documents:
            if doc.team not in ("all", team):
                continue
            if doc.access == "restricted" and not allow_restricted:
                continue
            overlap = len(q & _tokens(doc.title + " " + doc.text))
            if overlap == 0:
                continue
            # Re-rank: title hits and coverage beat raw overlap alone.
            title_hits = len(q & _tokens(doc.title))
            score = overlap + 2 * title_hits
            scored.append({"doc_id": doc.doc_id, "title": doc.title,
                           "score": score, "coverage": round(overlap / max(len(q), 1), 3)})
        scored.sort(key=lambda r: (-r["score"], r["doc_id"]))
        result = scored[:top_k]
        self._cache[key] = (now, [dict(r) for r in result])
        return result


# --- 3. Agent workflow: logging, approval, human review, fallback -----------

@dataclass
class WorkflowRun:
    case_id: str
    status: str                  # completed | human_review | fallback
    answer: str
    confidence: float
    audit: list[str] = field(default_factory=list)


class AgentWorkflow:
    """Retrieval-grounded agent step with safeguards.

    Low confidence or high-impact cases route to human review; no
    retrieved evidence triggers a safe fallback instead of an invented
    answer. Every decision is written to the audit log.
    """

    def __init__(self, pipeline: RetrievalPipeline,
                 review_below: float = 0.5):
        self.pipeline = pipeline
        self.review_below = review_below
        self.log: list[WorkflowRun] = []

    def run(self, case_id: str, question: str, team: str = "all",
            high_impact: bool = False, approved: bool = False) -> WorkflowRun:
        audit = [f"discovery case {case_id}: question received"]
        hits = self.pipeline.search(question, team=team)
        if not hits:
            run = WorkflowRun(case_id, "fallback",
                              "No supporting business data found; routed to analyst queue.",
                              0.0, audit + ["no evidence retrieved -> fallback, no answer invented"])
        else:
            confidence = hits[0]["coverage"]
            citations = ", ".join(h["doc_id"] for h in hits)
            answer = f"Grounded answer citing [{citations}]"
            if high_impact and not approved:
                run = WorkflowRun(case_id, "human_review", answer, confidence,
                                  audit + ["high-impact case -> approval step required"])
            elif confidence < self.review_below:
                run = WorkflowRun(case_id, "human_review", answer, confidence,
                                  audit + [f"confidence {confidence} below {self.review_below} -> human review"])
            else:
                run = WorkflowRun(case_id, "completed", answer, confidence,
                                  audit + [f"evidence [{citations}] -> completed"])
        self.log.append(run)
        return run


# --- 4. Evaluation & production monitoring ----------------------------------

@dataclass
class RunMetric:
    latency_ms: float
    cost_usd: float
    quality: float               # 0..1 judged quality
    wrong_answer: bool = False


class EvalMonitor:
    """Track quality, speed, cost and failures; alert past thresholds."""

    def __init__(self, max_p95_ms: float = 2000.0, max_wrong_rate: float = 0.05,
                 max_cost_per_run: float = 0.10):
        self.metrics: list[RunMetric] = []
        self.max_p95_ms = max_p95_ms
        self.max_wrong_rate = max_wrong_rate
        self.max_cost_per_run = max_cost_per_run

    def record(self, metric: RunMetric) -> None:
        if not 0.0 <= metric.quality <= 1.0:
            raise ValueError("quality must be in [0, 1]")
        self.metrics.append(metric)

    def summary(self) -> dict:
        if not self.metrics:
            return {"runs": 0, "alerts": ["no runs recorded"]}
        lat = sorted(m.latency_ms for m in self.metrics)
        p95 = lat[min(len(lat) - 1, int(0.95 * len(lat)))]
        wrong_rate = sum(m.wrong_answer for m in self.metrics) / len(self.metrics)
        mean_cost = sum(m.cost_usd for m in self.metrics) / len(self.metrics)
        mean_quality = sum(m.quality for m in self.metrics) / len(self.metrics)
        alerts = []
        if p95 > self.max_p95_ms:
            alerts.append(f"p95 latency {p95:.0f}ms above {self.max_p95_ms:.0f}ms")
        if wrong_rate > self.max_wrong_rate:
            alerts.append(f"wrong-answer rate {wrong_rate:.2%} above {self.max_wrong_rate:.0%}")
        if mean_cost > self.max_cost_per_run:
            alerts.append(f"mean cost ${mean_cost:.3f} above ${self.max_cost_per_run:.2f}")
        return {"runs": len(self.metrics), "p95_latency_ms": p95,
                "wrong_answer_rate": round(wrong_rate, 4),
                "mean_cost_usd": round(mean_cost, 4),
                "mean_quality": round(mean_quality, 3), "alerts": alerts}


def demo() -> dict:
    """Seeded end-to-end demo: discovery -> retrieval -> workflow -> eval."""
    cases = [
        DiscoveryCase("care ticket summarization", 4000, 6, 0.9, False, True, True),
        DiscoveryCase("invoice field checks", 9000, 2, 0.1, True, False, True),
        DiscoveryCase("field notes triage", 800, 10, 0.95, False, True, False),
    ]
    docs = [
        Document("KB-1", "Ticket summary guide", "summarize care ticket history and next steps"),
        Document("KB-2", "Escalation policy", "escalate care ticket when outage affects many customers"),
        Document("KB-3", "Network capacity plan", "capacity planning for network sites", team="network"),
        Document("KB-4", "Restricted pricing", "ticket pricing discounts", access="restricted"),
    ]
    pipeline = RetrievalPipeline(docs)
    workflow = AgentWorkflow(pipeline)
    runs = [
        workflow.run("C-1", "summarize care ticket history"),
        workflow.run("C-2", "summarize care ticket history"),          # cache hit
        workflow.run("C-3", "quantum satellite billing dispute"),      # fallback
        workflow.run("C-4", "escalate care ticket outage", high_impact=True),
    ]
    monitor = EvalMonitor()
    for latency, cost, quality, wrong in [
            (420, 0.02, 0.95, False), (380, 0.02, 0.92, False),
            (510, 0.03, 0.88, False), (2600, 0.04, 0.60, True)]:
        monitor.record(RunMetric(latency, cost, quality, wrong))
    return {
        "opportunities": rank_opportunities(cases),
        "runs": [{"case": r.case_id, "status": r.status,
                  "confidence": r.confidence} for r in runs],
        "cache": {"hits": pipeline.cache_hits, "misses": pipeline.cache_misses},
        "evaluation": monitor.summary(),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(demo(), indent=2))
