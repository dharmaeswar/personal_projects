"""Deterministic TF-IDF retrieval over seeded synthetic pharmacy documents.

The corpus is invented: no real member, drug, or claims data. Retrieval
is the evidence step behind the RAG answers the service returns.
"""

import math
import re

DOCUMENTS = [
    {
        "doc_id": "PA-001",
        "title": "Prior authorization workflow",
        "text": (
            "Prior authorization checks whether a prescribed drug needs "
            "approval before the pharmacy can dispense it. The check looks "
            "at the member plan, the drug formulary tier, step therapy "
            "rules, and quantity limits. A request is approved, denied, or "
            "sent back for more clinical information."
        ),
    },
    {
        "doc_id": "RF-002",
        "title": "Refill reminder program",
        "text": (
            "Refill reminders notify members when a maintenance medication "
            "is due for refill. The program uses the last fill date, the "
            "days supply, and the member contact preference. Members can "
            "confirm, delay, or cancel a refill from the reminder message."
        ),
    },
    {
        "doc_id": "DI-003",
        "title": "Drug interaction check",
        "text": (
            "The drug interaction check screens a new prescription against "
            "the member active medication list. It flags major interactions, "
            "duplicate therapy, and allergy conflicts. A pharmacist reviews "
            "every major interaction flag before the prescription is filled."
        ),
    },
    {
        "doc_id": "CP-004",
        "title": "Copay assistance and affordability",
        "text": (
            "Copay assistance programs lower the member out-of-pocket cost "
            "for specialty drugs. Eligibility depends on the plan benefit, "
            "the drug, and the member household income band. The program "
            "applies the assistance amount at the point of sale."
        ),
    },
    {
        "doc_id": "MO-005",
        "title": "Mail-order fulfillment service levels",
        "text": (
            "Mail-order fulfillment ships maintenance medications to the "
            "member home. The service level target is five business days "
            "from order to delivery. Orders are tracked from intake through "
            "verification, fill, quality check, and shipment."
        ),
    },
    {
        "doc_id": "ST-006",
        "title": "Step therapy rules",
        "text": (
            "Step therapy requires trying a lower-cost drug first before a "
            "higher-cost drug is covered. The rule lists the first-step "
            "drugs, the second-step drugs, and the exception criteria. A "
            "clinician can request an exception with supporting notes."
        ),
    },
]

_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text):
    """Lowercase word tokens; used by the index and the tests."""
    return _TOKEN.findall(text.lower())


def chunk_text(text, max_chars=240):
    """Split text into chunks no longer than max_chars, on word boundaries."""
    words = text.split()
    chunks, current = [], ""
    for word in words:
        candidate = (current + " " + word).strip()
        if len(candidate) > max_chars and current:
            chunks.append(current)
            current = word
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


class RetrievalIndex:
    """TF-IDF index over the seeded documents."""

    def __init__(self, documents=None):
        self.documents = list(documents if documents is not None else DOCUMENTS)
        self._doc_freq = {}
        for doc in self.documents:
            for term in set(tokenize(doc["text"])):
                self._doc_freq[term] = self._doc_freq.get(term, 0) + 1
        self._count = len(self.documents)

    def _idf(self, term):
        return math.log((1 + self._count) / (1 + self._doc_freq.get(term, 0))) + 1.0

    def score(self, query, doc):
        """TF-IDF cosine-style score of one document for a query."""
        query_terms = tokenize(query)
        if not query_terms:
            return 0.0
        doc_terms = tokenize(doc["text"])
        doc_len = len(doc_terms)
        total = 0.0
        for term in set(query_terms):
            tf = doc_terms.count(term) / doc_len
            total += tf * self._idf(term) * query_terms.count(term)
        return total

    def retrieve(self, query, top_k=3):
        """Return the top_k documents as {doc_id, title, score, snippet}."""
        scored = [
            (self.score(query, doc), doc)
            for doc in self.documents
        ]
        scored = [(s, d) for s, d in scored if s > 0]
        scored.sort(key=lambda pair: pair[0], reverse=True)
        results = []
        for score, doc in scored[:top_k]:
            results.append(
                {
                    "doc_id": doc["doc_id"],
                    "title": doc["title"],
                    "score": round(score, 4),
                    "snippet": chunk_text(doc["text"])[0],
                }
            )
        return results
