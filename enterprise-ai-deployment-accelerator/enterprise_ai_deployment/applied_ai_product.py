"""Full-stack applied-AI product slice with cost and SSDLC gates.

Added Dec 14, 2026 for the Deloitte Applied AI Engineer I role
(req 367407): high-visibility full-stack products with GenAI/agentic
capabilities built in, owning inference, token and cloud cost, and
shipping through an automated SSDLC with quality checks.

Honest scope: a local, deterministic model of that product shape.
The API layer is a plain route dispatcher (no web framework, no
Angular/React/Node/C# claim), retrieval reuses this project's
keyword DocStore (not a vector database), the trace/run records are
LangFuse/MLflow-shaped local dicts (neither tool is a dependency),
and no LLM, cloud account or real customer data is touched. A real
model (OpenAI/Anthropic/open-source) plugs into ``answer_question``
behind the same grounding and cost gates.
"""

from dataclasses import dataclass, field

from .retrieval import DocStore, Document

# SSDLC quality gates: every gate must pass before a release ships.
SSDLC_GATES = (
    "unit_tests_passing",
    "code_review_approved",
    "security_scan_clean",
    "eval_suite_passing",
    "cost_budget_within_limit",
    "observability_traces_on",
    "rollback_plan_ready",
)


@dataclass
class CostLedger:
    """Token/inference/cloud cost accounting with a hard budget gate."""

    budget_usd: float
    spent_usd: float = 0.0
    entries: list = field(default_factory=list)

    def charge(self, kind: str, units: float, rate_usd: float) -> dict:
        if kind not in ("tokens", "inference", "cloud"):
            raise ValueError(f"unknown cost kind: {kind}")
        if units < 0 or rate_usd < 0:
            raise ValueError("units and rate must be non-negative")
        amount = round(units * rate_usd, 6)
        entry = {"kind": kind, "units": units, "amount_usd": amount,
                 "allowed": self.spent_usd + amount <= self.budget_usd}
        if entry["allowed"]:
            self.spent_usd = round(self.spent_usd + amount, 6)
            self.entries.append(entry)
        return entry

    def summary(self) -> dict:
        by_kind = {}
        for e in self.entries:
            by_kind[e["kind"]] = round(by_kind.get(e["kind"], 0.0)
                                       + e["amount_usd"], 6)
        return {"budget_usd": self.budget_usd, "spent_usd": self.spent_usd,
                "remaining_usd": round(self.budget_usd - self.spent_usd, 6),
                "by_kind": by_kind}


@dataclass
class TraceLog:
    """LangFuse/MLflow-shaped local run records (not those tools)."""

    runs: list = field(default_factory=list)

    def record(self, name: str, inputs: dict, outputs: dict,
               metrics: dict) -> dict:
        run = {"run_id": f"run-{len(self.runs) + 1:04d}", "name": name,
               "inputs": dict(inputs), "outputs": dict(outputs),
               "metrics": dict(metrics)}
        self.runs.append(run)
        return run

    def mean_metric(self, key: str) -> float:
        vals = [r["metrics"][key] for r in self.runs if key in r["metrics"]]
        return round(sum(vals) / len(vals), 4) if vals else 0.0


@dataclass
class AppliedAIProduct:
    """One product: seeded docs, cost ledger, traces, release gates."""

    store: DocStore
    ledger: CostLedger
    traces: TraceLog = field(default_factory=TraceLog)
    gates: dict = field(default_factory=dict)

    def answer_question(self, question: str) -> dict:
        """RAG-shaped answer: retrieve, cite, or refuse; charge tokens."""
        if not question.strip():
            raise ValueError("question is required")
        hits = self.store.search(question, top_k=3)
        charge = self.ledger.charge("tokens", len(question.split()) + 40,
                                     0.00001)
        if not charge["allowed"]:
            result = {"status": "budget_exceeded", "answer": None,
                      "citations": []}
        elif not hits:
            result = {"status": "refused_no_evidence", "answer": None,
                      "citations": []}
        else:
            result = {"status": "answered",
                      "answer": hits[0].text,
                      "citations": [h.doc_id for h in hits]}
        self.traces.record("answer_question", {"question": question},
                           {"status": result["status"]},
                           {"grounded": 1.0 if result["citations"] else 0.0,
                            "cost_usd": charge["amount_usd"]})
        return result

    def handle(self, method: str, path: str, payload: dict = None) -> tuple:
        """Full-stack API shape: route dispatch returning (status, body)."""
        payload = payload or {}
        if method == "GET" and path == "/api/health":
            return 200, {"status": "ok"}
        if method == "POST" and path == "/api/questions":
            if "question" not in payload:
                return 400, {"error": "question is required"}
            return 200, self.answer_question(payload["question"])
        if method == "GET" and path == "/api/cost":
            return 200, self.ledger.summary()
        if method == "GET" and path == "/api/traces":
            return 200, {"runs": len(self.traces.runs),
                         "mean_grounded": self.traces.mean_metric("grounded")}
        return 404, {"error": f"no route for {method} {path}"}

    def release_decision(self) -> dict:
        """SSDLC gate: ship only when every named quality gate passes."""
        unknown = set(self.gates) - set(SSDLC_GATES)
        if unknown:
            raise ValueError(f"unknown SSDLC gates: {unknown}")
        blockers = [g for g in SSDLC_GATES if not self.gates.get(g, False)]
        return {"ship": not blockers, "blockers": blockers}


def seeded_product(budget_usd: float = 1.0) -> AppliedAIProduct:
    """Synthetic internal product knowledge base for demos and tests."""
    store = DocStore()
    for doc in (
        Document("KB-1", "Release process",
                 "Releases ship daily after unit tests, code review, "
                 "security scan and the eval suite all pass."),
        Document("KB-2", "Cost ownership",
                 "Each product team owns its inference, token and cloud "
                 "cost and reviews the ledger weekly against budget."),
        Document("KB-3", "Agent grounding",
                 "Agentic answers must cite retrieved documents and "
                 "refuse when no evidence supports an answer."),
    ):
        store.add(doc)
    return AppliedAIProduct(store=store,
                            ledger=CostLedger(budget_usd=budget_usd))
