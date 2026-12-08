"""Service orchestration: the ask path and the evaluation job.

``AIService.ask`` runs the full production path for one question:
sanitize input, block prompt injection, enforce the rate limit, retrieve
evidence, stream the answer, track cost and latency, and write an audit
record. The evaluation job replays a seeded question set and scores
answers against expected keywords, which is the automated regression
testing of AI-generated output the posting asks for.
"""

import time

from .guardrails import sanitize, detect_injection, audit_entry
from .observability import Metrics, Tracer, log_event
from .queue import JobQueue
from .retrieval import RetrievalIndex
from .streaming import CostTracker, TokenBucket, collect_stream

# Seeded regression set: question -> keywords the answer must contain.
EVAL_SET = [
    ("How does prior authorization work?", ["approval", "formulary"]),
    ("When is a refill reminder sent?", ["refill", "days supply"]),
    ("What does the drug interaction check flag?", ["interaction", "pharmacist"]),
    ("How does copay assistance lower cost?", ["out-of-pocket", "specialty"]),
    ("How long does mail-order delivery take?", ["five business days"]),
    ("What is step therapy?", ["lower-cost", "exception"]),
]


class AIService:
    """Production AI application service."""

    def __init__(self, rate_capacity=10, rate_refill=1.0):
        self.index = RetrievalIndex()
        self.rate_limiter = TokenBucket(capacity=rate_capacity,
                                        refill_per_second=rate_refill)
        self.costs = CostTracker()
        self.metrics = Metrics()
        self.tracer = Tracer()
        self.queue = JobQueue(max_retries=3)
        self.audit_log = []
        self.queue.register("eval_run", self._run_eval_job)

    def _audit(self, event, actor, details):
        entry = audit_entry(event, actor=actor, details=details)
        self.audit_log.append(entry)
        return entry

    def ask(self, question, client_id, model="llm-small", stream=True):
        """Answer one question; returns a result dict (never raises)."""
        started = time.monotonic()
        self.metrics.increment("requests_total")

        cleaned, redactions = sanitize(question)
        if detect_injection(cleaned):
            self.metrics.increment("requests_error")
            self._audit("injection_blocked", client_id,
                        {"question": cleaned[:80]})
            return {"status": "refused", "reason": "prompt injection detected",
                    "redactions": redactions}

        if not self.rate_limiter.allow(client_id):
            self.metrics.increment("requests_error")
            self._audit("rate_limited", client_id, {"model": model})
            return {"status": "rate_limited",
                    "reason": "too many requests; retry after backoff",
                    "redactions": redactions}

        with self.tracer.span("retrieve"):
            hits = self.index.retrieve(cleaned, top_k=3)
        if not hits:
            latency_ms = round((time.monotonic() - started) * 1000, 2)
            self.metrics.increment("requests_error")
            self._audit("no_evidence", client_id, {"question": cleaned[:80]})
            return {"status": "no_evidence",
                    "reason": "no retrieved evidence for this question",
                    "redactions": redactions}

        with self.tracer.span("generate"):
            answer = " ".join(hit["snippet"] for hit in hits)
            answer = "Based on retrieved guidance: " + answer
            streamed = collect_stream(answer, chunk_chars=60, max_chunks=50)
        answer_clean, out_redactions = sanitize(streamed["text"])
        latency_ms = round((time.monotonic() - started) * 1000, 2)

        cost = self.costs.record(client_id, model, cleaned, answer_clean,
                                 latency_ms)
        self.metrics.observe_latency("ask", latency_ms)
        self._audit("answer_served", client_id,
                    {"citations": [h["doc_id"] for h in hits],
                     "cost_usd": cost["cost_usd"],
                     "redactions": len(redactions) + len(out_redactions)})
        return {
            "status": "ok",
            "answer": answer_clean if stream else answer_clean,
            "citations": [h["doc_id"] for h in hits],
            "scores": [h["score"] for h in hits],
            "chunks": streamed["chunks"],
            "truncated": streamed["truncated"],
            "cost_usd": cost["cost_usd"],
            "latency_ms": latency_ms,
            "redactions": redactions + out_redactions,
        }

    def submit_eval_job(self, questions=None):
        """Enqueue an automated evaluation / regression run."""
        payload = {"questions": questions if questions is not None
                   else [q for q, _ in EVAL_SET]}
        return self.queue.submit("eval_run", payload)

    def _run_eval_job(self, payload):
        """Score each seeded question against its expected keywords."""
        results = []
        for question in payload["questions"]:
            expected = dict(EVAL_SET).get(question, [])
            outcome = self.ask(question, client_id="eval-runner")
            passed = (
                outcome["status"] == "ok"
                and all(word.lower() in outcome["answer"].lower()
                        for word in expected)
            )
            results.append({"question": question, "passed": passed,
                            "citations": outcome.get("citations", [])})
        passed = sum(1 for r in results if r["passed"])
        report = {
            "total": len(results),
            "passed": passed,
            "failed": len(results) - passed,
            "pass_rate": round(passed / len(results), 4) if results else 0.0,
            "results": results,
        }
        self._audit("eval_run_completed", "eval-runner",
                    {"pass_rate": report["pass_rate"]})
        return report

    def health(self):
        """Health + SLO snapshot for the /health endpoint."""
        snapshot = self.metrics.snapshot()
        return {
            "status": "healthy" if not snapshot["slo_breaches"] else "degraded",
            "requests": self.metrics.counters.get("requests_total", 0),
            "error_rate": snapshot["error_rate"],
            "slo_breaches": snapshot["slo_breaches"],
            "queue": self.queue.status_counts(),
            "costs": self.costs.totals(),
        }

    def structured_log(self, level, event, **fields):
        return log_event(level, event, **fields)
