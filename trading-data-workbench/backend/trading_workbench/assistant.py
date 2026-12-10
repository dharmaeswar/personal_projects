"""Grounded RAG assistant over seeded workbench documentation.

Added Dec 10, 2026 for the AbbVie Full-Stack Software Engineer II
application (Req R00154755), whose preferred qualifications name
integrating LLM/AI capabilities into software: prompt design, tool use,
RAG, and memory management.

Honest scope: no live LLM is called. Retrieval is deterministic TF-IDF
over a small seeded corpus, the composer is extractive (it only repeats
retrieved passages, each with a citation), and it abstains when nothing
retrieved is relevant. A real LLM plugs into the same
``build_prompt -> compose`` seam and its draft would go through the same
citation check. Tool use is explicit: a question naming an instrument
symbol triggers the ``latest_quote`` tool against the workbench store,
and the tool result is cited separately from document passages.
Conversation memory is bounded (last N turns) and only carries cited
facts forward.
"""

import math
import re
from collections import Counter, deque

# Seeded corpus: short docs about this service (synthetic demo content).
CORPUS = [
    {"id": "doc-orders", "title": "Placing orders",
     "text": "Market orders fill at the latest mid price. Limit orders fill "
             "only when the limit price crosses the mid, otherwise they stay "
             "open. Sells are rejected with HTTP 422 when the position does "
             "not cover them. Replaying an Idempotency-Key returns the "
             "original order instead of creating a duplicate."},
    {"id": "doc-data-quality", "title": "Data quality checks",
     "text": "Quote series are checked for positive prices, bid at or below "
             "last at or below ask, spread within 200 basis points, no "
             "future timestamps, no duplicate timestamps, and no gaps over "
             "two hours. The data-quality endpoint reports rows checked and "
             "issues per symbol."},
    {"id": "doc-positions", "title": "Positions and P&L",
     "text": "Positions are computed from filled orders: quantity, average "
             "cost, market value at the latest quote, and unrealised profit "
             "and loss. Open limit orders do not change a position until "
             "they fill."},
    {"id": "doc-audit", "title": "Audit trail",
     "text": "Every order decision is written to an append-only SHA-256 "
             "hash-chained audit log. Editing or deleting an earlier entry "
             "breaks the chain, so a reviewer can verify the trail. The log "
             "holds order facts only, no account-holder data."},
    {"id": "doc-deployment", "title": "Deployment and observability",
     "text": "The backend is Python standard library only and ships with a "
             "Dockerfile for container deployment. Health and metrics "
             "endpoints expose status, uptime, and per-route request counts "
             "in Prometheus format for observability."},
    {"id": "doc-storage", "title": "Storage",
     "text": "The demo store is SQLite in memory. The schema file is "
             "standard SQL written to run unchanged on PostgreSQL, the "
             "intended production store, with relational tables for "
             "instruments, quotes, orders, and positions."},
]

_STOP = {"the", "a", "an", "is", "are", "how", "what", "when", "does", "do",
         "i", "me", "my", "of", "to", "in", "on", "for", "and", "or", "it"}


def _tokens(text):
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP]


class Retriever:
    """Deterministic TF-IDF retrieval over the seeded corpus."""

    def __init__(self, corpus=CORPUS):
        self.corpus = corpus
        self._tf = [Counter(_tokens(d["title"] + " " + d["text"])) for d in corpus]
        df = Counter()
        for tf in self._tf:
            df.update(tf.keys())
        n = len(corpus)
        self._idf = {t: math.log((n + 1) / (c + 1)) + 1.0 for t, c in df.items()}

    def search(self, query, k=3):
        q = Counter(_tokens(query))
        scored = []
        for doc, tf in zip(self.corpus, self._tf):
            score = sum(q[t] * tf.get(t, 0) * self._idf.get(t, 1.0) for t in q)
            if score > 0:
                scored.append((score, doc))
        scored.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
        return [{"id": d["id"], "title": d["title"], "text": d["text"],
                 "score": round(s, 4)} for s, d in scored[:k]]


def build_prompt(question, passages, memory=()):
    """Prompt design seam: grounded instructions + cited context + memory."""
    lines = [
        "Answer only from the cited passages below. Cite every claim as "
        "[doc-id]. If the passages do not answer the question, say so.",
    ]
    for turn in memory:
        lines.append(f"Earlier cited fact: {turn}")
    for p in passages:
        lines.append(f"[{p['id']}] {p['text']}")
    lines.append(f"Question: {question}")
    return "\n".join(lines)


class Assistant:
    """RAG + tool use + bounded memory over the workbench."""

    def __init__(self, store=None, retriever=None, memory_turns=4):
        self.store = store
        self.retriever = retriever or Retriever()
        self.memory = deque(maxlen=memory_turns)

    def _tool_latest_quote(self, question):
        """Tool use: a named instrument symbol triggers a live store read."""
        if self.store is None:
            return None
        for inst in self.store.list_instruments():
            if re.search(rf"\b{inst['symbol']}\b", question.upper()):
                quote = self.store.latest_quote(inst["symbol"])
                return {"tool": "latest_quote", "symbol": inst["symbol"],
                        "quote": quote}
        return None

    def ask(self, question):
        if not question or not question.strip():
            raise ValueError("question is required")
        passages = self.retriever.search(question)
        tool_result = self._tool_latest_quote(question)
        prompt = build_prompt(question, passages, tuple(self.memory))
        if not passages and tool_result is None:
            return {"answer": "I do not have a retrieved passage that answers "
                              "that question.",
                    "citations": [], "tool_result": None,
                    "abstained": True, "prompt": prompt}
        parts, citations = [], []
        for p in passages[:2]:
            parts.append(f"{p['text']} [{p['id']}]")
            citations.append(p["id"])
        if tool_result is not None:
            q = tool_result["quote"]
            parts.append(
                f"Latest {tool_result['symbol']} quote: bid {q['bid']}, "
                f"ask {q['ask']}, last {q['last']} [tool:latest_quote]")
            citations.append("tool:latest_quote")
        answer = " ".join(parts)
        self.memory.append(answer)
        return {"answer": answer, "citations": citations,
                "tool_result": tool_result, "abstained": False,
                "prompt": prompt}
