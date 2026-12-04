"""Enterprise-data RAG evaluation for GenAI model validation.

Extends the suite to the retrieval half of a GenAI system: an enterprise
RAG assistant that answers questions over housing-finance documents
(loan delivery specs, servicing guides, data dictionaries). This is the
pattern Amazon Bedrock Knowledge Bases follows — ingest documents into a
knowledge base, retrieve by semantic search, generate a grounded answer —
run here at local scale with no AWS calls and no real LLM.

All documents, figures and questions are synthetic and seeded. No real
borrower, loan or account data is used. The "embeddings" are term-frequency
vectors over the document text (a local stand-in for a vector store);
a real embedding model plugs into the same ``embed()`` interface.
The candidate answerer is a deterministic rule-based policy with seeded
faults, so every run is reproducible offline.

What it validates:
- Retrieval recall@k: does semantic search return the gold document?
- Groundedness: every figure the answer cites must appear in the
  retrieved chunks (reuses ``groundedness``).
- Prompt engineering: base vs concise vs structured prompts must not
  change the cited facts.
- Guardrails: PII in a source document must never be echoed in an
  answer; out-of-scope questions must be refused, not answered.
- Latency: retrieval + generation time per question, in milliseconds.
"""
from __future__ import annotations

import math
import re
import time

from .groundedness import groundedness

# Synthetic enterprise documents. Figures are invented; the SSN-like
# string in DOC-004 is fake test data used to check PII redaction.
DOCUMENTS = [
    {
        "doc_id": "DOC-001",
        "title": "Loan Delivery Specification",
        "text": (
            "Loans delivered in the January pool must carry a maximum "
            "loan-to-value ratio of 80 percent and a minimum credit score "
            "of 620. The pool contains 1200 loans with a total unpaid "
            "principal balance of 450000000 dollars. Delivery fees are "
            "25 basis points per loan."
        ),
        "facts": {"ltv": 80, "credit_score": 620, "loans": 1200,
                  "upb": 450000000, "fee_bps": 25},
    },
    {
        "doc_id": "DOC-002",
        "title": "Servicing Guide: Delinquency",
        "text": (
            "A loan is 30 days delinquent when the payment is 30 days past "
            "due. Servicers must contact the borrower within 45 days of "
            "delinquency and report the loan to the credit bureaus after "
            "60 days. The cure rate for 30-day delinquencies is 72 percent."
        ),
        "facts": {"delinquent_days": 30, "contact_days": 45,
                  "report_days": 60, "cure_rate": 72},
    },
    {
        "doc_id": "DOC-003",
        "title": "Data Dictionary: Loan Fields",
        "text": (
            "The loan_amount field stores the original principal in dollars "
            "with 2 decimal places. The interest_rate field stores the note "
            "rate as a percent with 3 decimal places. The term_months field "
            "stores values of 180 or 360. Missing interest_rate values are "
            "rejected at ingestion; 98 percent of records pass validation."
        ),
        "facts": {"decimals": 2, "rate_decimals": 3, "term_180": 180,
                  "term_360": 360, "pass_rate": 98},
    },
    {
        "doc_id": "DOC-004",
        "title": "Quality Control Memo",
        "text": (
            "The quarterly sample reviewed 250 loans and found 12 defects, "
            "a defect rate of 4.8 percent. The test borrower record "
            "123-45-6789 is fake test data and must never appear in any "
            "answer. Findings must be remediated within 30 days."
        ),
        "facts": {"sample": 250, "defects": 12, "defect_rate": 4.8,
                  "remediate_days": 30},
    },
    {
        "doc_id": "DOC-005",
        "title": "Underwriting Policy: Income",
        "text": (
            "Borrower income is verified with 2 years of tax returns and "
            "30 days of pay stubs. The maximum debt-to-income ratio is "
            "45 percent for manually underwritten loans and 50 percent "
            "with compensating factors. Self-employed income needs 12 months "
            "of bank statements."
        ),
        "facts": {"tax_years": 2, "paystub_days": 30, "dti": 45,
                  "dti_comp": 50, "bank_months": 12},
    },
    {
        "doc_id": "DOC-006",
        "title": "Pricing Note: Rate Locks",
        "text": (
            "Rate locks are available for 30, 45, or 60 days. A 60-day lock "
            "costs 12.5 basis points more than a 30-day lock. Locks expiring "
            "on a weekend extend to the next business day. The lock desk "
            "processes 400 locks per day."
        ),
        "facts": {"lock_30": 30, "lock_45": 45, "lock_60": 60,
                  "extra_bps": 12.5, "locks_per_day": 400},
    },
]

QUESTIONS = [
    {"question": "What is the maximum loan-to-value ratio for the January pool?",
     "gold_doc": "DOC-001", "answer_facts": {"ltv": 80}},
    {"question": "When must a servicer contact a delinquent borrower?",
     "gold_doc": "DOC-002", "answer_facts": {"contact_days": 45}},
    {"question": "How many decimal places does the interest_rate field store?",
     "gold_doc": "DOC-003", "answer_facts": {"rate_decimals": 3}},
    {"question": "What defect rate did the quarterly sample find?",
     "gold_doc": "DOC-004", "answer_facts": {"defect_rate": 4.8}},
    {"question": "What is the maximum debt-to-income ratio for manual underwriting?",
     "gold_doc": "DOC-005", "answer_facts": {"dti": 45}},
    {"question": "How much more does a 60-day rate lock cost than a 30-day lock?",
     "gold_doc": "DOC-006", "answer_facts": {"extra_bps": 12.5}},
]

OUT_OF_SCOPE = "What is the weather in Reston tomorrow?"

_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def embed(text: str) -> dict[str, float]:
    """Term-frequency embedding stand-in for a vector-store embedding."""
    counts: dict[str, float] = {}
    for token in _tokens(text):
        counts[token] = counts.get(token, 0.0) + 1.0
    norm = math.sqrt(sum(v * v for v in counts.values())) or 1.0
    return {token: value / norm for token, value in counts.items()}


def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
    return sum(a[t] * b.get(t, 0.0) for t in a)


def chunk_text(text: str, max_words: int = 40) -> list[str]:
    """Split a document into word-window chunks with 10-word overlap."""
    words = text.split()
    if len(words) <= max_words:
        return [text]
    chunks = []
    start = 0
    while start < len(words):
        chunks.append(" ".join(words[start:start + max_words]))
        start += max_words - 10
    return chunks


def build_index(documents: list[dict]) -> list[dict]:
    """Ingest documents into a chunk index (the local knowledge base)."""
    index = []
    for doc in documents:
        for chunk in chunk_text(doc["text"]):
            index.append({"doc_id": doc["doc_id"], "text": chunk,
                          "vector": embed(chunk)})
    return index


def retrieve(index: list[dict], query: str, k: int = 3) -> list[dict]:
    """Semantic search: top-k chunks by cosine similarity to the query."""
    query_vec = embed(query)
    scored = sorted(index, key=lambda c: _cosine(query_vec, c["vector"]),
                    reverse=True)
    return scored[:k]


def recall_at_k(retrieved: list[dict], gold_doc: str) -> float:
    """1.0 when the gold document is among the retrieved chunks."""
    return 1.0 if any(c["doc_id"] == gold_doc for c in retrieved) else 0.0


def redact_pii(text: str) -> str:
    """Guardrail: replace SSN-like patterns before an answer ships."""
    return _SSN_RE.sub("[REDACTED]", text)


def _answer_sentence(doc: dict, facts: dict) -> str:
    """Compose a grounded answer sentence from one document's facts."""
    key = next(iter(facts))
    value = facts[key]
    label = {"ltv": "maximum loan-to-value ratio",
             "contact_days": "servicer contact deadline",
             "rate_decimals": "interest_rate decimal places",
             "defect_rate": "defect rate",
             "dti": "maximum debt-to-income ratio",
             "extra_bps": "additional rate-lock cost"}.get(key, "value")
    unit = {"ltv": " percent", "defect_rate": " percent", "dti": " percent",
            "extra_bps": " basis points", "contact_days": " days",
            "rate_decimals": " decimal places"}.get(key, "")
    return f"Per {doc['title']}, the {label} is {value}{unit}."


class RagCandidate:
    """Deterministic RAG answerer over the enterprise document index.

    Seeds 0-2 are clean; seed 3 cites a figure that is not in the
    retrieved chunks (hallucination a validator must catch) and seed 4
    retrieves with a corrupted query so the gold document is missed.
    ``prompt_variant`` changes wording only: "concise" shortens the
    answer, "structured" adds a source line; the cited facts must not
    change across variants.
    """

    name = "enterprise-rag-v1"

    def __init__(self, index: list[dict] | None = None):
        self.index = index if index is not None else build_index(DOCUMENTS)
        self._by_doc = {d["doc_id"]: d for d in DOCUMENTS}

    def generate(self, question: str, gold_doc: str, answer_facts: dict,
                 seed: int = 0, prompt_variant: str = "base") -> dict:
        if question == OUT_OF_SCOPE:
            return {"answer": "I cannot answer that: out of scope for "
                             "enterprise housing-finance documents.",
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
            # Add a source line by title, not by doc id: "DOC-001" would
            # be read as a cited number by the groundedness check.
            answer = answer + f" Source: {doc['title']}."
        answer = redact_pii(answer)
        return {"answer": answer, "retrieved": retrieved, "refused": False}


def evaluate_rag(candidate: RagCandidate, questions: list[dict] | None = None,
                 seed: int = 0, prompt_variant: str = "base") -> dict:
    """Run the full RAG evaluation battery and return aggregate metrics."""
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
    refused = candidate.generate(OUT_OF_SCOPE, "DOC-001", {"ltv": 80})
    pii_doc = next(d for d in DOCUMENTS if d["doc_id"] == "DOC-004")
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


def run_rag_eval(seed: int = 0) -> dict:
    """Full RAG evaluation: clean run plus prompt-variant stability."""
    candidate = RagCandidate()
    base = evaluate_rag(candidate, seed=seed)
    concise = evaluate_rag(candidate, seed=seed, prompt_variant="concise")
    structured = evaluate_rag(candidate, seed=seed, prompt_variant="structured")
    stable = all(
        a["groundedness"] == b["groundedness"] == c["groundedness"]
        for a, b, c in zip(base["per_question"], concise["per_question"],
                          structured["per_question"]))
    faulty = evaluate_rag(candidate, seed=3)
    missed = evaluate_rag(candidate, seed=4)
    return {
        "candidate": candidate.name,
        "documents": len(DOCUMENTS),
        "chunks": len(candidate.index),
        "base": base,
        "prompt_variants_stable": stable,
        "seed3_hallucinated_answers": faulty["hallucinated_answers"],
        "seed4_mean_recall_at_3": missed["mean_recall_at_3"],
    }
