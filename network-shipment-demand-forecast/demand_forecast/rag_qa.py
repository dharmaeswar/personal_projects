"""Retrieval-grounded Q&A over the leadership report (RAG, no LLM).

The report text is the only knowledge source. Questions are answered
by retrieving the most relevant passages and quoting them with their
passage numbers — nothing is generated from outside the report, so an
answer can never cite a number the report does not contain. When no
passage is close enough, the answer says so instead of guessing.

Retrieval is a small TF-IDF index built with numpy only: no external
LLM, no API call, no LangChain dependency. The module is the honest
shape of RAG — retrieve first, answer only from what was retrieved —
and a model-backed generator can plug into the same interface later.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

import numpy as np

TOKEN_RE = re.compile(r"[a-z0-9]+")
# Generic words carry no content: without this filter a single shared
# word such as "of" could out-score a real topical match in a short passage.
STOPWORDS = frozenset(
    "a an the of to in on for and or is are was were be been what which "
    "how many much does do did can could should would will next this that "
    "it its as at by with from per".split()
)
# A question must clear this cosine similarity to count as answered.
MIN_SIMILARITY = 0.15


@dataclass
class Passage:
    """One retrievable chunk of the report, with its 1-based number."""

    number: int
    text: str


@dataclass
class Answer:
    """A grounded answer: retrieved passages plus the question's status."""

    question: str
    passages: list[Passage]
    similarities: list[float]
    found: bool

    def text(self) -> str:
        """Plain-text answer: quoted passages, or an explicit no-answer."""
        if not self.found:
            return (
                "No passage in the leadership report answers this question. "
                "The report covers hub-day totals, peak day, backtest MAPE/RMSE "
                "per model, the forecast window, and staffing shortfalls only."
            )
        lines = [f"Q: {self.question}", ""]
        for passage, sim in zip(self.passages, self.similarities):
            lines.append(f"[{passage.number}] (score {sim:.2f}) {passage.text}")
        return "\n".join(lines)


def split_passages(report: str) -> list[Passage]:
    """Split a report into non-empty paragraph passages, numbered from 1."""
    chunks = [chunk.strip() for chunk in report.split("\n\n")]
    return [Passage(i + 1, chunk) for i, chunk in enumerate(chunks) if chunk]


def _tokens(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall(text.lower()) if t not in STOPWORDS]


class ReportIndex:
    """TF-IDF index over report passages, built with numpy only."""

    def __init__(self, passages: list[Passage]):
        self.passages = passages
        vocab: dict[str, int] = {}
        docs: list[dict[int, int]] = []
        for passage in passages:
            counts: dict[int, int] = {}
            for token in _tokens(passage.text):
                idx = vocab.setdefault(token, len(vocab))
                counts[idx] = counts.get(idx, 0) + 1
            docs.append(counts)
        self.vocab = vocab
        n_docs = max(len(passages), 1)
        idf = np.zeros(len(vocab))
        for token, idx in vocab.items():
            df = sum(1 for counts in docs if idx in counts)
            idf[idx] = math.log(n_docs / df) + 1.0
        self.idf = idf
        matrix = np.zeros((len(passages), len(vocab)))
        for row, counts in enumerate(docs):
            for idx, count in counts.items():
                matrix[row, idx] = count * idf[idx]
            norm = np.linalg.norm(matrix[row])
            if norm > 0:
                matrix[row] /= norm
        self.matrix = matrix

    def search(self, query: str, top_k: int = 2) -> list[tuple[Passage, float]]:
        """Top-k passages by cosine similarity to the query (best first)."""
        if not self.passages or not query.strip():
            return []
        vector = np.zeros(len(self.vocab))
        for token in _tokens(query):
            idx = self.vocab.get(token)
            if idx is not None:
                vector[idx] += 1.0
        vector = vector * self.idf
        norm = np.linalg.norm(vector)
        if norm == 0:
            return []
        vector /= norm
        scores = self.matrix @ vector
        ranked = sorted(range(len(scores)), key=lambda i: -scores[i])
        return [(self.passages[i], float(scores[i])) for i in ranked[:top_k]]


def answer_question(report: str, question: str, top_k: int = 2) -> Answer:
    """Answer a question from the report, or say it is not covered."""
    passages = split_passages(report)
    hits = ReportIndex(passages).search(question, top_k=top_k)
    hits = [(p, s) for p, s in hits if s >= MIN_SIMILARITY]
    return Answer(
        question=question,
        passages=[p for p, _ in hits],
        similarities=[s for _, s in hits],
        found=bool(hits),
    )
