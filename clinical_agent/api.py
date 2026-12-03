"""FastAPI REST layer for the Agentic Clinical Assistant.

Exposes the agent as a small production-style service so care-team tools
can call it over HTTP instead of only through the CLI:

- ``GET /health`` — liveness check.
- ``POST /ask`` — run the agent on one request (RAG retrieval, tool calls,
  human-in-the-loop approval for sends/escalations, redacted audit trail).
- ``GET /kb/search`` — direct retrieval over the care-guidance knowledge base.
- ``GET /eval`` — run the six-case acceptance eval suite and report pass/fail.

All data stays synthetic and local: no model API calls, no network access,
no real patients. Run with ``uvicorn clinical_agent.api:app --reload``.
"""

from typing import Optional

from fastapi import FastAPI, Query
from pydantic import BaseModel, Field

from .agent import Agent
from .evals import run_evals
from .retrieval import search

app = FastAPI(title="Agentic Clinical Assistant", version="1.1.0")


class AskRequest(BaseModel):
    """One care-team request to the agent."""

    request: str = Field(..., min_length=1, description="What the care team asks.")
    patient_id: Optional[str] = Field(
        default=None, description="De-identified patient id, e.g. P-1001."
    )
    approve: bool = Field(
        default=False,
        description="Clinician approval for sends/escalations. False holds them.",
    )


@app.get("/health")
def health():
    """Liveness check."""
    return {"status": "ok"}


@app.post("/ask")
def ask(payload: AskRequest):
    """Run the agent: retrieve guidance, call tools, answer with an audit trail."""
    result = Agent().run(
        payload.request, patient_id=payload.patient_id, approve_send=payload.approve
    )
    return result


@app.get("/kb/search")
def kb_search(q: str = Query(..., min_length=1), top_k: int = Query(3, ge=1, le=10)):
    """Rank care-guidance documents for a query (TF-IDF retrieval)."""
    hits = search(q, top_k=top_k)
    return [
        {"doc_id": doc["doc_id"], "title": doc["title"], "score": score}
        for doc, score in hits
    ]


@app.get("/eval")
def eval_suite():
    """Run the acceptance eval suite and report how many cases passed."""
    results = run_evals()
    passed = sum(1 for result in results if result["passed"])
    return {"passed": passed, "total": len(results), "cases": results}
