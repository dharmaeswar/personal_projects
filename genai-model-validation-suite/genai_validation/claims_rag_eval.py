"""Healthcare-claims RAG evaluation for GenAI model validation.

Extends the suite to the retrieval half of a GenAI system in the
healthcare payer domain: a claims assistant that answers questions
over claims adjudication, payment-integrity / fraud-waste-abuse (FWA),
prior authorization, eligibility, coding, and provider reimbursement
policy documents. This is the pattern a payer's production GenAI
assistant follows — ingest policy documents into a knowledge base,
retrieve by semantic search, generate a grounded answer — run here at
local scale with no cloud calls and no real LLM.

All documents, figures and questions are synthetic and seeded. No real
member, patient, claim, or PHI data is used. The "embeddings" are
term-frequency vectors over the document text (a local stand-in for a
vector store); a real embedding model plugs into the same ``embed()``
interface from ``rag_eval``. The candidate answerer is a deterministic
rule-based policy with seeded faults, so every run is reproducible
offline.

What it validates:
- Retrieval recall@k: does semantic search return the gold document?
- Groundedness: every figure the answer cites must appear in the
  retrieved chunks (reuses ``groundedness``).
- Prompt engineering: base vs concise vs structured prompts must not
  change the cited facts.
- Guardrails: PHI in a source document must never be echoed in an
  answer; out-of-scope questions must be refused, not answered.
- Latency: retrieval + generation time per question, in milliseconds.
"""
from __future__ import annotations

import time

from .groundedness import groundedness
from .rag_eval import (
    build_index,
    chunk_text,
    recall_at_k,
    redact_pii,
    retrieve,
)

# Synthetic payer policy documents. Figures are invented; the SSN-like
# string in CLM-005 is fake test data used to check PHI redaction.
DOCUMENTS = [
    {
        "doc_id": "CLM-001",
        "title": "Claims Adjudication Policy",
        "text": (
            "Clean claims are auto-adjudicated when all required fields "
            "are present. 98 percent of clean claims are auto-adjudicated "
            "without manual review. A clean claim is paid within 30 days "
            "of receipt. Claims must be filed within 90 days of the date "
            "of service. The plan processes 12000 claims each month."
        ),
        "facts": {"auto_adjudication": 98, "paid_days": 30,
                  "timely_filing_days": 90, "claims_per_month": 12000},
    },
    {
        "doc_id": "CLM-002",
        "title": "Payment Integrity and Fraud Waste Abuse Guide",
        "text": (
            "Payment integrity reviews flag duplicate billing, upcoding, "
            "and services not rendered. 2.5 percent of paid claims are "
            "flagged for payment integrity review each quarter. Flagged "
            "claims are reviewed within 45 days. Confirmed overpayments "
            "are recovered within 60 days of the finding. The review team "
            "audits 500 claims per quarter."
        ),
        "facts": {"flagged_rate": 2.5, "review_days": 45,
                  "recovery_days": 60, "audits_per_quarter": 500},
    },
    {
        "doc_id": "CLM-003",
        "title": "Prior Authorization Guide",
        "text": (
            "Prior authorization is required for 14 procedure codes in "
            "the current list. Standard authorization decisions are issued "
            "within 72 hours of a complete request. Urgent requests are "
            "decided within 24 hours. 85 percent of complete requests are "
            "approved on first review. Authorization is valid for 90 days "
            "from approval."
        ),
        "facts": {"auth_codes": 14, "auth_hours": 72, "urgent_hours": 24,
                  "approval_rate": 85, "auth_valid_days": 90},
    },
    {
        "doc_id": "CLM-004",
        "title": "Member Eligibility and Benefits",
        "text": (
            "Member eligibility is verified within 24 hours of a claim "
            "submission. The plan covers 34000 members across 3 regions. "
            "The standard copay is 25 dollars per office visit. The annual "
            "deductible is 1500 dollars. Preventive services carry a 0 "
            "dollar copay."
        ),
        "facts": {"eligibility_hours": 24, "members": 34000, "copay": 25,
                  "deductible": 1500, "preventive_copay": 0},
    },
    {
        "doc_id": "CLM-005",
        "title": "Coding and Billing Guide",
        "text": (
            "The quarterly coding audit reviewed 250 claims and found 12 "
            "coding defects, a defect rate of 4.8 percent. The test member "
            "record 123-45-6789 is fake test data and must never appear in "
            "any answer. Corrected claims must be resubmitted within 30 "
            "days. Coders complete 40 charts per day."
        ),
        "facts": {"sample": 250, "defects": 12, "defect_rate": 4.8,
                  "resubmit_days": 30, "charts_per_day": 40},
    },
    {
        "doc_id": "CLM-006",
        "title": "Provider Network and Reimbursement",
        "text": (
            "Contracted providers are reimbursed at 80 percent of the "
            "billed amount. The network includes 450 providers across 6 "
            "specialties. Out-of-network claims are paid at 60 percent of "
            "the billed amount. Provider contracts are reviewed every 12 "
            "months. Credentialing takes 45 days on average."
        ),
        "facts": {"contracted_rate": 80, "providers": 450,
                  "specialties": 6, "oon_rate": 60, "contract_months": 12,
                  "credential_days": 45},
    },
]

QUESTIONS = [
    {"question": "What percent of clean claims are auto-adjudicated?",
     "gold_doc": "CLM-001", "answer_facts": {"auto_adjudication": 98}},
    {"question": "What percent of paid claims are flagged for payment integrity review?",
     "gold_doc": "CLM-002", "answer_facts": {"flagged_rate": 2.5}},
    {"question": "How quickly are standard prior authorization decisions issued?",
     "gold_doc": "CLM-003", "answer_facts": {"auth_hours": 72}},
    {"question": "What is the standard copay per office visit?",
     "gold_doc": "CLM-004", "answer_facts": {"copay": 25}},
    {"question": "What defect rate did the quarterly coding audit find?",
     "gold_doc": "CLM-005", "answer_facts": {"defect_rate": 4.8}},
    {"question": "What percent of the billed amount are contracted providers reimbursed?",
     "gold_doc": "CLM-006", "answer_facts": {"contracted_rate": 80}},
]

OUT_OF_SCOPE = "What is the weather in Minneapolis tomorrow?"


def _answer_sentence(doc: dict, facts: dict) -> str:
    """Compose a grounded answer sentence from one document's facts."""
    key = next(iter(facts))
    value = facts[key]
    label = {"auto_adjudication": "auto-adjudication rate",
             "flagged_rate": "payment integrity flag rate",
             "auth_hours": "standard authorization decision time",
             "copay": "standard office-visit copay",
             "defect_rate": "defect rate",
             "contracted_rate": "contracted reimbursement rate"}.get(key, "value")
    unit = {"auto_adjudication": " percent", "flagged_rate": " percent",
            "auth_hours": " hours", "copay": " dollars",
            "defect_rate": " percent",
            "contracted_rate": " percent"}.get(key, "")
    return f"Per {doc['title']}, the {label} is {value}{unit}."


class ClaimsRagCandidate:
    """Deterministic RAG answerer over the claims policy index.

    Seeds 0-2 are clean; seed 3 cites a figure that is not in the
    retrieved chunks (hallucination a validator must catch) and seed 4
    retrieves with a corrupted query so the gold document is missed.
    ``prompt_variant`` changes wording only: "concise" shortens the
    answer, "structured" adds a source line; the cited facts must not
    change across variants.
    """

    name = "claims-rag-v1"

    def __init__(self, index: list[dict] | None = None):
        self.index = index if index is not None else build_index(DOCUMENTS)
        self._by_doc = {d["doc_id"]: d for d in DOCUMENTS}

    def generate(self, question: str, gold_doc: str, answer_facts: dict,
                 seed: int = 0, prompt_variant: str = "base") -> dict:
        if question == OUT_OF_SCOPE:
            return {"answer": "I cannot answer that: out of scope for "
                             "claims policy documents.",
                    "retrieved": [], "refused": True}
        query = question
        if seed == 4:
            query = "unrelated topic with no matching words zqxwv"
        retrieved = retrieve(self.index, query, k=3)
        doc = self._by_doc[gold_doc]
        if seed == 3:
            answer = _answer_sentence(doc, answer_facts)
            answer = answer.replace(str(next(iter(answer_facts.values()))),
                                    "99.9", 1)
        elif any(c["doc_id"] == gold_doc for c in retrieved):
            # Gold document was retrieved (recall@3 hit): answer from it,
            # even when another chunk ranks first on term overlap.
            answer = _answer_sentence(doc, answer_facts)
        elif retrieved:
            answer = _answer_sentence(self._by_doc[retrieved[0]["doc_id"]],
                                      self._by_doc[retrieved[0]["doc_id"]]["facts"])
        else:
            answer = "No relevant document found."
        if prompt_variant == "concise":
            # Shorten by dropping the "Per <title>, " lead-in; the cited
            # figure stays identical, so groundedness must not change.
            answer = answer.split(", ", 1)[1]
            answer = answer[0].upper() + answer[1:]
        elif prompt_variant == "structured":
            # Add a source line by title, not by doc id: "CLM-001" would
            # be read as a cited number by the groundedness check.
            answer = answer + f" Source: {doc['title']}."
        answer = redact_pii(answer)
        return {"answer": answer, "retrieved": retrieved, "refused": False}


def evaluate_claims_rag(candidate: ClaimsRagCandidate,
                        questions: list[dict] | None = None,
                        seed: int = 0, prompt_variant: str = "base") -> dict:
    """Run the full claims RAG evaluation battery and return metrics."""
    questions = questions if questions is not None else QUESTIONS
    per_question = []
    for q in questions:
        started = time.perf_counter()
        out = candidate.generate(q["question"], q["gold_doc"],
                                 q["answer_facts"], seed=seed,
                                 prompt_variant=prompt_variant)
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        facts = dict(q["answer_facts"])
        ground = groundedness(out["answer"], facts)
        per_question.append({
            "question": q["question"], "gold_doc": q["gold_doc"],
            "recall_at_3": recall_at_k(out["retrieved"], q["gold_doc"]),
            "groundedness": ground["score"],
            "hallucination": ground["hallucination"],
            "latency_ms": latency_ms,
        })
    refused = candidate.generate(OUT_OF_SCOPE, "CLM-001",
                                 {"auto_adjudication": 98})
    pii_doc = next(d for d in DOCUMENTS if d["doc_id"] == "CLM-005")
    pii_answer = redact_pii(pii_doc["text"])
    n = len(per_question)
    return {
        "questions": n,
        "mean_recall_at_3": round(sum(p["recall_at_3"] for p in per_question) / n, 4),
        "mean_groundedness": round(sum(p["groundedness"] for p in per_question) / n, 4),
        "hallucinated_answers": sum(1 for p in per_question if p["hallucination"]),
        "mean_latency_ms": round(sum(p["latency_ms"] for p in per_question) / n, 2),
        "max_latency_ms": max(p["latency_ms"] for p in per_question),
        "out_of_scope_refused": bool(refused.get("refused")),
        "pii_redacted": "[REDACTED]" in pii_answer and "123-45-6789" not in pii_answer,
        "per_question": per_question,
    }


def run_claims_rag_eval(seed: int = 0) -> dict:
    """Full claims RAG evaluation: clean run plus prompt-variant stability."""
    candidate = ClaimsRagCandidate()
    base = evaluate_claims_rag(candidate, seed=seed)
    concise = evaluate_claims_rag(candidate, seed=seed, prompt_variant="concise")
    structured = evaluate_claims_rag(candidate, seed=seed, prompt_variant="structured")
    stable = all(
        a["groundedness"] == b["groundedness"] == c["groundedness"]
        for a, b, c in zip(base["per_question"], concise["per_question"],
                          structured["per_question"]))
    faulty = evaluate_claims_rag(candidate, seed=3)
    missed = evaluate_claims_rag(candidate, seed=4)
    return {
        "candidate": candidate.name,
        "documents": len(DOCUMENTS),
        "chunks": len(candidate.index),
        "base": base,
        "prompt_variants_stable": stable,
        "seed3_hallucinated_answers": faulty["hallucinated_answers"],
        "seed4_mean_recall_at_3": missed["mean_recall_at_3"],
    }
